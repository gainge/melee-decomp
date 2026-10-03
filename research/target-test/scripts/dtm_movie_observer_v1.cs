// Read-only observer for MovieManager in Dolphin a9544510 / MSVC x64.
// Locate by the complete immutable DTM header AND vector payload, never a
// guessed process address. No process writes, suspension, or injected code.
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

public sealed class DtmMovieObserver : IDisposable {
    [StructLayout(LayoutKind.Sequential)] struct Region {
        public UIntPtr BaseAddress, AllocationBase;
        public uint AllocationProtect;
        public ushort PartitionId;
        public UIntPtr RegionSize;
        public uint State, Protect, Type;
    }
    [DllImport("kernel32.dll", SetLastError=true)] static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool ReadProcessMemory(IntPtr process, UIntPtr address, byte[] buffer, UIntPtr size, out UIntPtr read);
    [DllImport("kernel32.dll")] static extern UIntPtr VirtualQueryEx(IntPtr process, UIntPtr address, out Region region, UIntPtr size);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);
    readonly IntPtr handle;
    readonly byte[] movie;
    ulong header;
    public ulong HeaderAddress { get { return header; } }
    public DtmMovieObserver(int pid, byte[] bytes) {
        movie=bytes;
        handle=OpenProcess(0x410, false, pid); // QUERY_INFORMATION | VM_READ
        if(handle==IntPtr.Zero) throw new Exception("Cannot open owned Dolphin for read-only observation");
    }
    byte[] Read(ulong address, int size) {
        var bytes=new byte[size]; UIntPtr count;
        if(!ReadProcessMemory(handle, (UIntPtr)address, bytes, (UIntPtr)size, out count) || count.ToUInt64()!=(ulong)size)
            throw new Exception("Incomplete host memory observation");
        return bytes;
    }
    static bool Equal(byte[] a,int start,byte[] b,int bstart,int count) {
        for(int i=0;i<count;i++) if(a[start+i]!=b[bstart+i]) return false;
        return true;
    }
    public void Locate() {
        var found=new List<ulong>();
        ulong address=0; Region region;
        while(VirtualQueryEx(handle,(UIntPtr)address,out region,(UIntPtr)Marshal.SizeOf(typeof(Region))).ToUInt64()!=0) {
            ulong begin=region.BaseAddress.ToUInt64(), length=region.RegionSize.ToUInt64();
            if(length==0 || begin+length<=address) break;
            address=begin+length;
            if(region.State!=0x1000 || region.Type!=0x20000 || (region.Protect&0x101)!=0) continue;
            for(ulong offset=0;offset<length;offset+=1048576) {
                int size=(int)Math.Min((ulong)1048576+512,length-offset);
                byte[] block;
                try { block=Read(begin+offset,size); } catch { continue; }
                for(int i=0;i+344<=block.Length;i+=8) {
                    if(block[i]!=68 || block[i+1]!=84 || block[i+2]!=77 || !Equal(block,i,movie,0,256)) continue;
                    ulong candidate=begin+offset+(ulong)i;
                    ulong first=BitConverter.ToUInt64(block,i+256), last=BitConverter.ToUInt64(block,i+264);
                    ulong capacity=BitConverter.ToUInt64(block,i+272), cursor=BitConverter.ToUInt64(block,i+280);
                    if(last<first || last-first!=(ulong)(movie.Length-256) || capacity<last || cursor>last-first || cursor%8!=0) continue;
                    if(BitConverter.ToUInt64(block,i+296)!=BitConverter.ToUInt64(movie,13)) continue;
                    try {
                        if(Equal(Read(first,movie.Length-256),0,movie,256,movie.Length-256) && !found.Contains(candidate)) found.Add(candidate);
                    } catch { }
                }
            }
        }
        if(found.Count!=1) throw new Exception("MovieManager identification ambiguous/missing: "+found.Count);
        header=found[0];
    }
    public ulong[] Observe() {
        if(header==0) throw new Exception("Movie observer not located");
        var bytes=Read(header-40,392);
        if(!Equal(bytes,40,movie,0,256)) throw new Exception("Movie header changed");
        ulong cursor=BitConverter.ToUInt64(bytes,320);
        if(cursor%8!=0 || cursor>(ulong)(movie.Length-256)) throw new Exception("Invalid movie cursor");
        // read-only, play mode, payload-byte cursor, VI frames, input count.
        return new ulong[]{bytes[0],BitConverter.ToUInt32(bytes,8),cursor,
                           BitConverter.ToUInt64(bytes,328),BitConverter.ToUInt64(bytes,360)};
    }
    public void Dispose() { CloseHandle(handle); }
}
