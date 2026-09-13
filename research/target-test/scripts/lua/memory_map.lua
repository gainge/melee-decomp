-- GALE01 US 1.02, DOL SHA1 08e0bf20134dfcb260699671004527b2d6bb1a45.
-- Read-only observation map. Source evidence and caveats: ../../lua-memory-map.md.
-- Addresses/offsets describe guest PPC layout; floats should be read as u32 bits.
local M = {
    source_revision = "800752fd81d8d6765fc2dc48584e3ded7f353289",
    expected_dol_sha1 = "08e0bf20134dfcb260699671004527b2d6bb1a45",
    address = {
        state_machine = 0x80479D30,
        scene_counters = 0x80479D58,
        scene_counter = 0x80479D60,
        vs_controller = 0x8046B6A0,
        target_exit = 0x80490BE0,
        stage_info = 0x8049E6C8,
        player_slots = 0x80453080,
        pad_lib = 0x804C1F78,
        pad_master = 0x804C1FAC,
        pad_game = 0x804C21CC,
        pad_origin = 0x804A89B0,
        rng_seed_storage = 0x804D5F90,
        rng_seed_pointer = 0x804D5F94,
        perf_cpu_time_bits = 0x80407218,
        perf_start_time_hi = 0x804D76F8,
        perf_start_time_lo = 0x804D76FC,
    },
    routing = { current_mode = 0, pending_mode = 1, previous_mode = 2,
                current_minor = 3, previous_minor = 4, next_minor = 5 }, -- u8
    scene = { counter0 = 0, counter4 = 4, counter8 = 8, counterC = 12 }, -- u32
    match = {
        phase = 0, pauser = 1, terminate_match = 6, singleplayer = 7,
        outcome = 8, match_over = 0xE, -- u8 (pauser s8)
        frames = 0x24, timer_seconds = 0x28, -- u32
        timer_subframes = 0x2C, -- u16
        result = 0x24C, result_frames = 0x254, -- MatchEnd; u32 at result+8
    },
    target_exit = { outcome = 0x10, result_frames = 0x14 }, -- populated on scene exit
    stage = { flags = 0x84, ground_kind = 0x88, -- u32
              targets_initial = 0x6D2, targets_remaining = 0x6D4,
              targets_complete_mask = 0x20 }, -- counts s16
    player = { stride = 0xE90, state = 0, character_kind = 4, player_kind = 8,
               transformed = 0xC, entities = 0xB0 },
    gobj = { user_data = 0x2C },
    fighter = {
        gobj = 0, kind = 4, spawn_number = 8, player_id = 0xC,
        motion_id = 0x10, animation_id = 0x14, facing = 0x2C,
        self_velocity = 0x80, knockback_velocity = 0x8C,
        attack_shield_velocity = 0x98, unknown_velocity = 0xA4,
        position = 0xB0, previous_position = 0xBC, position_delta = 0xC8,
        ground_or_air = 0xE0, ground_velocity = 0xEC,
        controller_index = 0x61A, -- u8; use for pad slot, not fighter player_id
        lstick = 0x620, cstick = 0x638, analog_trigger = 0x650, -- float arrays
        held_buttons = 0x65C, pressed_buttons = 0x668, released_buttons = 0x66C,
        animation_frame = 0x894,
    },
    pad_lib = { slots = 0, read_slot = 1, write_slot = 2, count = 3,
                queue = 8 }, -- u8 except pointer queue
    pad = { stride = 0x44, buttons = 0, last_buttons = 4, pressed = 8,
            repeated = 0xC, released = 0x10, repeat_count = 0x14,
            stick_x = 0x18, stick_y = 0x19, cstick_x = 0x1A, cstick_y = 0x1B,
            analog_l = 0x1C, analog_r = 0x1D, analog_a = 0x1E, analog_b = 0x1F,
            normalized_stick_x = 0x20, normalized_stick_y = 0x24,
            normalized_cstick_x = 0x28, normalized_cstick_y = 0x2C,
            normalized_l = 0x30, normalized_r = 0x34,
            normalized_a = 0x38, normalized_b = 0x3C,
            cross_dir = 0x40, error = 0x41 },
    raw_pad = { stride = 0xC, queue_entry_stride = 0x30, buttons = 0,
                stick_x = 2, stick_y = 3, cstick_x = 4, cstick_y = 5,
                analog_l = 6, analog_r = 7, analog_a = 8, analog_b = 9,
                error = 0xA },
    expected = { target_test_major = 0xF, target_test_css_minor = 0, target_test_play_minor = 1, pichu_character_kind = 0x18,
                 pichu_fighter_kind = 0x17, pichu_stage_id = 0x31,
                 pichu_ground_kind = 0x38, target_count = 10 },
}

-- MEM1-only reads; reject null, unaligned and out-of-bounds guest structures.
function M.valid_pointer(address, bytes, alignment)
    bytes = bytes or 4
    alignment = alignment or 4
    return type(address) == "number" and address == math.floor(address)
        and address >= 0x80000000 and bytes >= 0
        and address + bytes <= 0x81800000 and address % alignment == 0
end

-- Return pointer or nil, reason. Does not dereference stale pointers outside mode:
-- caller must first establish relevant gameplay phase and initialized player state.
function M.player_fighter(slot)
    if type(slot) ~= "number" or slot % 1 ~= 0 or slot < 0 or slot >= 6 then
        return nil, "invalid player slot"
    end
    local player = M.address.player_slots + slot * M.player.stride
    local transformed = ReadValue8(player + M.player.transformed)
    if transformed > 1 then return nil, "invalid transformed entity index" end
    local gobj = ReadValue32(player + M.player.entities + transformed * 4)
    if not M.valid_pointer(gobj, 0x38) then return nil, "absent or invalid GObj" end
    local fighter = ReadValue32(gobj + M.gobj.user_data)
    if not M.valid_pointer(fighter, 0x23EC) then return nil, "absent or invalid Fighter" end
    if ReadValue32(fighter + M.fighter.gobj) ~= gobj then
        return nil, "fighter GObj backlink mismatch"
    end
    return fighter, gobj
end

function M.rng_seed()
    local pointer = ReadValue32(M.address.rng_seed_pointer)
    if not M.valid_pointer(pointer, 4) then return nil, "invalid RNG seed pointer" end
    return ReadValue32(pointer), pointer
end

return M
