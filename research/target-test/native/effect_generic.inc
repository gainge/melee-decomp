/* Generic effect banks for course and DTM runs.
 *
 * Effects are an excluded subsystem coupled to gameplay through shared RNG
 * (coverage/module-scope.json): generator and particle scripts, effect
 * callbacks and particle events on effect-model tracks draw HSD_Rand. Every
 * bank's generator descriptors and texture-group headers are typed here so the
 * original generator, particle and effect code runs unchanged in its original
 * draw order. Display data stays out: texture images, palettes, DObjs,
 * materials and shape animation are never typed, and the texture/TEV sinks
 * that consume them are omitted where they are called. Effect models are
 * typed when first created; joint kinds the host does not represent fail. */

typedef struct NativeEffectBank {
    const u8* body;
    u32 size;
    u32 model_count;
    EF_EffectDesc* models;
    u8* model_ready;
} NativeEffectBank;
static NativeEffectBank native_effect_banks[51];

static u32 bank_word(const NativeEffectBank* b, u32 offset)
{
    if (offset > b->size - 4) native_fail("effect bank word outside archive");
    return be32(b->body + offset);
}
static float bank_float(const NativeEffectBank* b, u32 offset)
{
    u32 word = bank_word(b, offset);
    float value;
    memcpy(&value, &word, 4);
    return value;
}

/* Course particle tables are archive symbols. Fighter and common banks name
 * the same tables through the first two words of their effect data. */
static void native_particle_bank(unsigned bank, const u8* body, u32 size, u32 cmd, u32 tex)
{
    NativeEffectBank archive = { .body = body, .size = size };
    const NativeEffectBank* b = &archive;
    if (size < 60 || cmd > size - 12 || tex > size - 4)
        native_fail("invalid effect bank roots");
    /* psInitDataBankLocate/Load, version 0x40..0x43 layout. */
    u32 header = bank_word(b, cmd);
    unsigned version = header >> 16;
    if (version < 0x40 || version > 0x43 || (header & 0xffff) != bank)
        native_fail("unsupported effect generator bank version");
    u32 base = bank_word(b, cmd + 4), count = bank_word(b, cmd + 8);
    if (count > 4096 || base > 65536 || count > (size - cmd - 12) / 4)
        native_fail("invalid effect generator bank count");
    HSD_PSCmdList** table = calloc(base + count, sizeof(*table));
    if (!table) native_fail("effect generator table allocation failed");
    for (u32 i = 0; i < count; ++i) {
        u32 relative = bank_word(b, cmd + 12 + 4 * i);
        if (!relative) continue;
        if (cmd > size - 60 || relative > size - 60 - cmd) native_fail("effect generator offset outside archive");
        u32 offset = cmd + relative, end = size;
        /* A descriptor's inline script runs to the next descriptor or table. */
        for (u32 j = 0; j < count; ++j) {
            u32 other = bank_word(b, cmd + 12 + 4 * j);
            if (other && other > relative && other < end - cmd) end = cmd + other;
        }
        if (tex > offset && tex < end) end = tex;
        if (end - offset < 60) native_fail("truncated effect generator descriptor");
        u8* memory = calloc(1, end - offset);
        if (!memory) native_fail("effect generator descriptor allocation failed");
        memcpy(memory, body + offset, end - offset);
        HSD_PSCmdList* desc = (HSD_PSCmdList*) memory;
        desc->type = be16(body + offset);
        desc->texGroup = be16(body + offset + 2);
        desc->genLife = be16(body + offset + 4);
        desc->life = be16(body + offset + 6);
        desc->kind = (be32(body + offset + 8) & 0xF1FFFFFF) | 0x08000000;
        for (u32 field = 12; field < 60; field += 4) {
            u32 word = be32(body + offset + field);
            memcpy(memory + field, &word, 4);
        }
        table[base + i] = desc;
    }
    u32 groups = bank_word(b, tex);
    if (groups > 1024 || groups > (size - tex - 4) / 4)
        native_fail("invalid effect texture group count");
    HSD_PSTexGroup** textures = calloc(groups ? groups : 1, sizeof(*textures));
    if (!textures) native_fail("effect texture table allocation failed");
    for (u32 i = 0; i < groups; ++i) {
        u32 relative = bank_word(b, tex + 4 + 4 * i);
        if (!relative) continue;
        if (tex > size - 24 || relative > size - 24 - tex) native_fail("effect texture group outside archive");
        u32 offset = tex + relative;
        u32 num = be32(body + offset);
        if (num > 4096) native_fail("invalid effect texture group");
        /* Headers only: texture and palette images are drawing data. */
        HSD_PSTexGroup* group = calloc(1, sizeof(*group) + 2 * num * sizeof(u8*));
        if (!group) native_fail("effect texture group allocation failed");
        group->num = num;
        group->fmt = be32(body + offset + 4);
        group->tlutfmt = be32(body + offset + 8);
        group->width = be32(body + offset + 12);
        group->height = be32(body + offset + 16);
        group->palnum = be16(body + offset + 20);
        group->palflag = be16(body + offset + 22);
        textures[i] = group;
    }
    /* hsd_8039F05C indexes psTexGroupArray[bank][texGroup] for every generator
     * it creates; every descriptor of every shipped bank is in range. */
    for (u32 i = 0; i < count; ++i)
        if (table[base + i] && table[base + i]->texGroup >= groups)
            native_fail("effect generator texture group outside bank");
    psCmdListArray[bank] = base + count;
    ptclref_804D0E5C[bank] = table;
    psTexGroupArray[bank] = textures;
}

static void native_effect_bank(unsigned bank, u8* body, u32 size)
{
    if (bank >= 51 || native_effect_banks[bank].body || size < 16)
        native_fail("invalid effect bank registration");
    NativeEffectBank* b = &native_effect_banks[bank];
    b->body = body;
    b->size = size;
    u32 cmd = bank_word(b, 0), tex = bank_word(b, 4);
    if (!cmd && !tex) {
        /* Model effects only (Peach's bank): efAsync_LoadSync loads no
         * particle bank. The model table stores no length and the original
         * indexes it unchecked; native_effect_model_ensure validates each
         * record it is asked for. */
        b->model_count = (size - 8) / sizeof(u32[5]);
        b->models = calloc(b->model_count ? b->model_count : 1, sizeof(EF_EffectDesc));
        b->model_ready = calloc(b->model_count ? b->model_count : 1, 1);
        if (!b->models || !b->model_ready) native_fail("effect model table allocation failed");
        efAsync_DatEntries[bank].data = b->models;
        return;
    }
    if (cmd < 8 || tex < 8) native_fail("invalid effect bank roots");
    native_particle_bank(bank, body, size, cmd, tex);
    /* EffectDataTable: descriptors from +8 up to the first bank table. */
    u32 first = cmd < tex ? cmd : tex;
    b->model_count = (first - 8) / sizeof(u32[5]);
    b->models = calloc(b->model_count ? b->model_count : 1, sizeof(EF_EffectDesc));
    b->model_ready = calloc(b->model_count ? b->model_count : 1, 1);
    if (!b->models || !b->model_ready) native_fail("effect model table allocation failed");
    efAsync_DatEntries[bank].data = b->models;
}

static HSD_Joint* effect_joint(const NativeEffectBank* b, u32 offset, unsigned depth)
{
    if (!offset) return NULL;
    if (depth > 64 || offset > b->size - 64) native_fail("invalid effect model joint");
    u32 flags = bank_word(b, offset + 4);
    if (flags & (JOBJ_PTCL | JOBJ_SPLINE | JOBJ_INSTANCE))
        native_fail("unsupported effect model particle/spline/instance joint");
    if (bank_word(b, offset) || bank_word(b, offset + 60))
        native_fail("unsupported effect model joint class or constraint");
    HSD_Joint* joint = calloc(1, sizeof(*joint));
    if (!joint) native_fail("effect model joint allocation failed");
    joint->flags = flags;
    joint->child = effect_joint(b, bank_word(b, offset + 8), depth + 1);
    joint->next = effect_joint(b, bank_word(b, offset + 12), depth + 1);
    joint->rotation = (Vec3) {bank_float(b, offset + 20), bank_float(b, offset + 24), bank_float(b, offset + 28)};
    joint->scale = (Vec3) {bank_float(b, offset + 32), bank_float(b, offset + 36), bank_float(b, offset + 40)};
    joint->position = (Vec3) {bank_float(b, offset + 44), bank_float(b, offset + 48), bank_float(b, offset + 52)};
    /* The DObj list (+16) and inverse bind matrix (+56) only draw. */
    return joint;
}

static HSD_AnimJoint* effect_anim(const NativeEffectBank* b, u32 offset, unsigned depth)
{
    if (!offset) return NULL;
    if (depth > 64 || offset > b->size - 20) native_fail("invalid effect model animation");
    if (bank_word(b, offset + 12)) native_fail("unsupported effect model constraint animation");
    HSD_AnimJoint* anim = calloc(1, sizeof(*anim));
    if (!anim) native_fail("effect model animation allocation failed");
    anim->child = effect_anim(b, bank_word(b, offset), depth + 1);
    anim->next = effect_anim(b, bank_word(b, offset + 4), depth + 1);
    anim->flags = bank_word(b, offset + 16);
    u32 aobj = bank_word(b, offset + 8);
    if (!aobj) return anim;
    if (aobj > b->size - 16 || bank_word(b, aobj + 12))
        native_fail("unsupported effect model AObj binding");
    HSD_AObjDesc* desc = calloc(1, sizeof(*desc));
    if (!desc) native_fail("effect model AObj allocation failed");
    desc->flags = bank_word(b, aobj);
    desc->end_frame = bank_float(b, aobj + 4);
    HSD_FObjDesc** tail = &desc->fobjdesc;
    unsigned tracks = 0;
    for (u32 fobj = bank_word(b, aobj + 8); fobj; fobj = bank_word(b, fobj)) {
        if (++tracks > 256 || fobj > b->size - 20) native_fail("invalid effect model track");
        HSD_FObjDesc* track = calloc(1, sizeof(*track));
        if (!track) native_fail("effect model track allocation failed");
        track->length = bank_word(b, fobj + 4);
        track->startframe = bank_float(b, fobj + 8);
        track->type = b->body[fobj + 12];
        track->frac_value = b->body[fobj + 13];
        track->frac_slope = b->body[fobj + 14];
        u32 stream = bank_word(b, fobj + 16);
        if (!track->length || stream > b->size || track->length > b->size - stream)
            native_fail("effect model track stream outside archive");
        validate_stream(b->body + stream, track->length, track->frac_value, track->frac_slope);
        track->ad = (u8*) b->body + stream;
        *tail = track;
        tail = &track->next;
    }
    anim->aobjdesc = desc;
    return anim;
}

/* efLib_Create resolves gfx_id/1000 and gfx_id%1000 through
 * efAsync_DatEntries; type the requested model before it does. */
void native_effect_model_ensure(int gfx_id)
{
    unsigned bank = (unsigned) gfx_id / 1000, index = (unsigned) gfx_id % 1000;
    NativeEffectBank* b = bank < 51 ? &native_effect_banks[bank] : NULL;
    if (gfx_id < 0 || !b || !b->body || index >= b->model_count)
        native_fail("unsupported effect model bank or index");
    if (b->model_ready[index]) return;
    u32 root = 8 + 20 * index;
    EF_EffectDesc* desc = &b->models[index];
    desc->lifetime = bank_float(b, root);
    desc->model_desc.joint = effect_joint(b, bank_word(b, root + 4), 0);
    desc->model_desc.animjoint = effect_anim(b, bank_word(b, root + 8), 0);
    /* Material and shape animation (+12, +16) only draw. */
    b->model_ready[index] = 1;
}

static void native_effect_section(FILE* file, const char* magic, unsigned bank)
{
    unsigned char header[12];
    if (fread(header, 1, 12, file) != 12 || memcmp(header, magic, 8))
        native_fail("invalid effect package section");
    u32 size = (u32) header[8] | (u32) header[9] << 8 | (u32) header[10] << 16 | (u32) header[11] << 24;
    u8* body = HSD_MemAlloc(size);
    if (fread(body, 1, size, file) != size) native_fail("truncated effect package section");
    native_effect_bank(bank, body, size);
}
