"""Prepare Windows Dolphin frame dumps and encode them with WSL's FFmpeg.

No third-party Python dependencies. The user-operated run command uses the stable
Windows launcher; agents use prepare and the capture queue instead.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile

SCRIPTS = Path(__file__).resolve().parent
LOCAL = SCRIPTS.parent / "local"
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
POWERSHELL = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
WINDOWS_LAUNCHER = (r"C:\Users\gaing\Documents\GitHub\melee-decomp\research\target-test\scripts"
                    r"\dolphin-launch.ps1")
VIDEO_PROBE = 'dtm-video-v2'


def launcher_arguments(trial, request):
    return [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", WINDOWS_LAUNCHER,
            "-Probe", VIDEO_PROBE, "-Trial", trial, "-ParametersFile", request.name]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_tools():
    for name in ("ffmpeg", "ffprobe"):
        if shutil.which(name) is None:
            raise ValueError(f"Missing WSL tool: {name}")
    encoders = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"],
                              capture_output=True, text=True, check=True).stdout
    if not re.search(r"\blibx264\b", encoders) or not re.search(r"\baac\b", encoders):
        raise ValueError("FFmpeg needs libx264 and AAC encoding support")


def prepare(movie, trial, reference=None, no_audio=False, local=LOCAL):
    check_tools()
    if not NAME.fullmatch(trial):
        raise ValueError("Trial must be lowercase words separated by hyphens")
    if reference and not NAME.fullmatch(reference):
        raise ValueError("Invalid reference trial")
    if (local / "captures" / trial).exists() or (local / "dolphin-launcher" / trial).exists():
        raise ValueError("Choose a fresh trial; existing exports are preserved")
    with movie.open("rb") as stream:
        header = stream.read(256)
    if (len(header) != 256 or header[:10] != b"DTM\x1aGALE01" or header[10] != 0
            or header[12] != 0 or header[137] != 1 or movie.stat().st_size <= 256
            or (movie.stat().st_size - 256) % 8):
        raise ValueError("Require a cold-boot GALE01 GameCube DTM with embedded settings")
    digest = sha256(movie)
    if reference:
        prior = read_json(local / "captures" / reference / "result.json")
        if prior.get("movie_sha256") != digest or prior.get("status") != "observed":
            raise ValueError("Reference must be an observed capture of this movie")
    # The launcher accepts movie basenames directly under captures. Use content
    # identity so arbitrary source names and paths need no launcher changes.
    captures = local / "captures"
    captures.mkdir(parents=True, exist_ok=True)
    staged = captures / f"video-{digest}.dtm"
    if staged.exists():
        if sha256(staged) != digest:
            raise ValueError("Staged movie hash mismatch")
    else:
        with staged.open("xb") as output, movie.open("rb") as source:
            shutil.copyfileobj(source, output)
        if sha256(staged) != digest:
            raise ValueError("Source movie changed while staging")
    parameters = {"MovieName": staged.name, "NoAudio": no_audio}
    if reference:
        parameters["ReferenceTrial"] = reference
    requests = captures / "launch-requests"
    requests.mkdir(exist_ok=True)
    request = requests / f"{trial}.json"
    with request.open("x", encoding="utf-8") as stream:
        json.dump(parameters, stream, indent=2)
        stream.write("\n")
    return request, parameters


def run_tool(arguments, log):
    with log.open("w") as stream:
        process = subprocess.run(arguments, stdout=stream, stderr=subprocess.STDOUT)
    if process.returncode:
        raise ValueError(f"{arguments[0]} failed; see {log}")


def validate_recovery(root, result):
    """Admit only v1's incorrect frame-count rejection; preserve its evidence."""
    if (result.get('schema') != 'btt.dtm-video.v1' or result.get('status') != 'rejected'
            or result.get('error') != 'Movie stopped before its declared frame count'
            or result.get('isolation_error')):
        raise ValueError('Recovery only supports the v1 frame-count rejection without isolation errors')
    boot, end = result.get('movie_at_boot', []), result.get('movie_at_end', [])
    if (len(boot) != 5 or len(end) != 5 or boot[:2] != [1, 2] or end[:3] != [1, 0, 0]
            or end[3] <= boot[3] or end[4] <= boot[4]):
        raise ValueError('Recovery requires observed read-only playback through movie end')
    if sha256(root / 'input.dtm') != result.get('movie_sha256'):
        raise ValueError('Recovery movie identity mismatch')
    if read_json(root / 'installation-before.json') != read_json(root / 'installation-after.json'):
        raise ValueError('Recovery requires unchanged pinned Dolphin installation')
    return {'reason': 'v1 incorrectly required observed VI frames >= DTM header frameCount',
            'original_result_sha256': sha256(root / 'result.json'),
            'movie_at_boot': boot, 'movie_at_end': end}


def cleanup_export(root, manifest_path):
    """Remove an export's media intermediates only after checking its final MP4."""
    root = root.resolve()
    manifest_path = manifest_path.resolve()
    manifest = read_json(manifest_path)
    if manifest.get('schema') != 'btt.dtm-video-encode.v1':
        raise ValueError('Cleanup requires a successful encoding manifest')
    work = manifest_path.parent
    if work.parent != root or not work.name.startswith('encode-'):
        raise ValueError('Encoding manifest must belong to this trial')
    output = Path(manifest['output'])
    if not output.is_file() or sha256(output) != manifest['output_sha256']:
        raise ValueError('Final MP4 is missing or changed; keeping all dumps')
    run_tool(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', str(output),
              '-f', 'null', '-'], work / 'cleanup-decode-check.log')
    candidates = []
    for dump in manifest['dumps']:
        path = Path(dump['path']).absolute()
        if path.is_file() and sha256(path) != dump['sha256']:
            raise ValueError('Raw dump changed; keeping all dumps')
        candidates.append(path)
    # DSP and unused DTK audio are both generated by the trial's isolated Dolphin.
    candidates += list((root / 'User/Dump/Audio').glob('*.wav'))
    candidates += list(work.glob('part-*.mp4')) + [work / 'video.mp4']
    records = []
    for path in candidates:
        path = path.absolute()
        if not path.exists():
            continue
        if path.resolve() == output.resolve():
            continue
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            raise ValueError(f'Unexpected cleanup path: {path}')
        records.append({'path': str(path), 'bytes': path.stat().st_size, 'sha256': sha256(path)})
    # Record the exact deletion plan before touching media. Preserve logs, the
    # original capture result, DTM, settings and all runner/evidence archives.
    previous = manifest.get('cleanup', {}).get('files', [])
    manifest['cleanup'] = {'status': 'pending', 'files': previous + records}
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n')
    for record in records:
        Path(record['path']).unlink()
    manifest['cleanup']['status'] = 'complete'
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n')
    return sum(record['bytes'] for record in records)


def encode(root, output=None, recover=False, keep_dumps=False):
    check_tools()
    result = read_json(root / "result.json")
    recovery = validate_recovery(root, result) if recover else None
    if not recover and (result.get("schema") != "btt.dtm-video.v1" or result.get("status") != "dumped"):
        raise ValueError("Capture did not finish a successful DTM frame dump")
    output = (output or root / "video.mp4").absolute()
    if output.exists():
        raise ValueError(f"Preserve existing video: {output}")
    if output.suffix.lower() != ".mp4" or not output.parent.is_dir():
        raise ValueError("Output must be an MP4 in an existing directory")
    frames = list((root / "User/Dump/Frames").glob("*.avi"))
    if not frames:
        raise ValueError("No AVI frame dumps found")
    try:
        frames.sort(key=lambda path: int(path.stem.rsplit("_", 1)[1]))
    except (ValueError, IndexError) as exc:
        raise ValueError("Unexpected Dolphin dump filename; expected trailing segment index") from exc
    audio = result["audio_requested"]
    waves = list((root / "User/Dump/Audio").glob("*_dspdump.wav"))
    if audio and (len(waves) != 1 or waves[0].stat().st_size <= 44):
        raise ValueError("Expected one nonempty Melee DSP audio dump")
    # Keep inputs on failure; successful exports clean media after verification.
    work = Path(tempfile.mkdtemp(prefix="encode-", dir=root)).absolute()
    parts = []
    for index, frame in enumerate(frames):
        part = work / f"part-{index:04}.mp4"
        run_tool(["ffmpeg", "-nostdin", "-n", "-hide_banner", "-i", str(frame),
                  "-map", "0:v:0", "-an", "-vf",
                  "scale=640:480:force_original_aspect_ratio=decrease,"
                  "pad=640:480:(ow-iw)/2:(oh-ih)/2,setsar=1",
                  "-c:v", "libx264", "-crf", "18", "-preset", "medium",
                  "-pix_fmt", "yuv420p", "-vsync", "vfr",
                  "-video_track_timescale", "90000", str(part)], work / f"encode-{index}.log")
        parts.append(part)
    listing = work / "parts.txt"
    listing.write_text("".join(f"file '{part.name}'\n" for part in parts))
    arguments = ["ffmpeg", "-nostdin", "-n", "-hide_banner", "-f", "concat", "-safe", "1", "-i", str(listing)]
    if audio:
        # Melee uses DSP audio; Dolphin also emits an unused DTK WAV.
        arguments += ["-i", str(waves[0]), "-map", "0:v:0", "-map", "1:a:0",
                      "-c:a", "aac", "-b:a", "192k", "-af", "apad", "-shortest"]
    else:
        arguments += ["-map", "0:v:0", "-an"]
    candidate = work / "video.mp4"
    arguments += ["-c:v", "copy", "-movflags", "+faststart", str(candidate)]
    run_tool(arguments, work / "mux.log")
    metadata = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format",
         "-of", "json", str(candidate)], capture_output=True, text=True, check=True).stdout)
    video = [stream for stream in metadata["streams"] if stream["codec_type"] == "video"]
    if len(video) != 1 or int(video[0]["nb_read_frames"]) < 1 or float(metadata["format"]["duration"]) <= 0:
        raise ValueError(f"Export contains no decodable video; see {work}")
    if audio and not any(stream["codec_type"] == "audio" for stream in metadata["streams"]):
        raise ValueError(f"Export contains no audio; see {work}")
    run_tool(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(candidate),
              "-f", "null", "-"], work / "decode-check.log")
    # Exclusive creation also protects against another encoder publishing first.
    with output.open("xb") as destination, candidate.open("rb") as source:
        shutil.copyfileobj(source, destination)
    manifest = {"schema": "btt.dtm-video-encode.v1", "output": str(output),
                "output_sha256": sha256(output), "capture": result, "recovery": recovery,
                "dumps": [{"path": str(path), "sha256": sha256(path)} for path in frames],
                "audio": str(waves[0]) if audio else None, "metadata": metadata,
                "ffmpeg_version": subprocess.run(["ffmpeg", "-version"], capture_output=True,
                                                  text=True, check=True).stdout}
    manifest_path = work / 'result.json'
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    if not keep_dumps:
        cleanup_export(root, manifest_path)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="Check the existing WSL FFmpeg installation")
    for name, help_text in (("prepare", "Stage a DTM and print launcher/queue commands"),
                            ("run", "User-operated export: plan, capture through launcher, encode in WSL")):
        prepare_parser = commands.add_parser(name, help=help_text)
        prepare_parser.add_argument("movie", type=Path)
        prepare_parser.add_argument("--trial", required=True)
        prepare_parser.add_argument("--reference-trial")
        prepare_parser.add_argument("--no-audio", action="store_true")
        prepare_parser.add_argument("--keep-dumps", action="store_true",
                                    help="Keep raw dumps and encoding intermediates after success")
    encode_parser = commands.add_parser("encode", help="Convert a completed frame dump to MP4 in WSL")
    encode_parser.add_argument("trial")
    encode_parser.add_argument("--output", type=Path)
    encode_parser.add_argument("--recover-frame-count", action="store_true",
                               help="Recover v1's frame-count rejection, preserving the original result")
    encode_parser.add_argument("--keep-dumps", action="store_true",
                               help="Keep raw dumps and encoding intermediates after success")
    cleanup_parser = commands.add_parser('cleanup', help='Clean media from a previously verified export')
    cleanup_parser.add_argument('trial')
    args = parser.parse_args()
    try:
        if args.command == "check":
            check_tools()
            print("WSL FFmpeg and FFprobe ready (libx264 + AAC); no Windows FFmpeg needed.")
        elif args.command in ("prepare", "run"):
            request, parameters = prepare(args.movie, args.trial, args.reference_trial, args.no_audio)
            if args.command == "run":
                # User invocation only. Agents must use the queue, whose policy
                # requires interactive approval for this new probe.
                arguments = launcher_arguments(args.trial, request)
                subprocess.run(arguments + ["-Plan"], check=True)
                subprocess.run(arguments, check=True)
                print(encode(LOCAL / "captures" / args.trial, keep_dumps=args.keep_dumps))
                return
            print(f"Prepared {request}\n")
            launcher = shlex.join(launcher_arguments(args.trial, request))
            print("User-operated launcher (preview first):\n" + launcher + " -Plan\n" + launcher)
            queue = [".venv/bin/python", "-B", str(SCRIPTS / "dolphin_queue.py"), "submit",
                     "--probe", VIDEO_PROBE, "--trial", args.trial, "--parameters",
                     json.dumps(parameters), "--requester", "dtm-video"]
            print("\nAgent capture queue (requires committed registration and interactive approval):\n" + shlex.join(queue))
            retention = ' --keep-dumps' if args.keep_dumps else ''
            print(f"\nAfter capture:\n.venv/bin/python -B {SCRIPTS / 'dump_dtm_video.py'} encode {args.trial}{retention}")
        else:
            if not NAME.fullmatch(args.trial):
                raise ValueError("Invalid trial name")
            root = LOCAL / 'captures' / args.trial
            if args.command == 'cleanup':
                manifests = sorted(root.glob('encode-*/result.json'), key=lambda p: p.stat().st_mtime)
                if not manifests:
                    raise ValueError('No successful encoding manifest found; keeping all dumps')
                removed = cleanup_export(root, manifests[-1])
                print(f'Cleaned {removed / (1024 * 1024):.1f} MiB; final MP4 and diagnostic records preserved.')
            else:
                print(encode(root, args.output, args.recover_frame_count, args.keep_dumps))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
