/* Generic fighter command-script decoding.
 *
 * Archive scripts are big-endian 32-bit words. The original interpreter steps
 * one CmdUnion per word, and on the host a CmdUnion cell is 8 bytes wide (it
 * holds a pointer). Decoding therefore builds a cell image parallel to the
 * whole archive body: word i becomes cell i, so goto/subroutine targets and
 * shared tails keep their original identity. Each cell's low 4 bytes hold the
 * word in the host layout of the fields its handlers read (from the generated
 * command_layout.c); the high 4 bytes keep the original word for handlers
 * that read bits through another layout. Pointer cells use all 8 bytes. */
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <melee/lb/types.h>

void native_fail(const char* message);
extern const unsigned char native_command_length[64];
void native_command_layout_init(void);

_Static_assert(sizeof(CmdUnion) == 8, "host command cells hold a pointer");

enum { ROLE_NONE, ROLE_START, ROLE_DATA, ROLE_POINTER };
enum { MAX_WORDS = 8, MAX_FIELDS = 16 };

typedef struct { unsigned char shift, width; } Field;
static Field fields[64][MAX_WORDS][MAX_FIELDS];
static unsigned char field_count[64][MAX_WORDS];
static bool pointer_word[64][MAX_WORDS];
static bool layout_ready;


static const uint8_t* image_body;
static uint32_t image_size;
static CmdUnion* image_cells;
static uint8_t* image_roles;

static uint32_t be32(const uint8_t* p)
{
    return (uint32_t) p[0] << 24 | (uint32_t) p[1] << 16 | (uint32_t) p[2] << 8 | p[3];
}

/* The host compiler and the GameCube ABI assign each bitfield the same bit
 * position within the struct; only the numbering direction differs. Measure
 * the host position from a field written with all ones. */
void native_command_field(unsigned op, unsigned word, const CmdUnion* probe)
{
    uint32_t mask, high;
    memcpy(&mask, probe, 4);
    memcpy(&high, (const uint8_t*) probe + 4, 4);
    if (op >= 64 || word >= MAX_WORDS || !mask || high)
        native_fail("invalid generated command field");
    unsigned shift = (unsigned) __builtin_ctz(mask);
    unsigned width = (unsigned) __builtin_popcount(mask);
    if (width < 32 && mask != (((1u << width) - 1u) << shift))
        native_fail("noncontiguous generated command field");
    for (unsigned i = 0; i < field_count[op][word]; ++i) {
        Field f = fields[op][word][i];
        if (f.shift == shift && f.width == width) return;
        if (shift < f.shift + f.width && f.shift < shift + width)
            native_fail("conflicting generated command field layouts");
    }
    if (field_count[op][word] == MAX_FIELDS)
        native_fail("generated command field table full");
    fields[op][word][field_count[op][word]++] = (Field) {shift, width};
}

void native_command_pointer(unsigned op, unsigned word)
{
    if (op >= 64 || word >= MAX_WORDS) native_fail("invalid generated command pointer");
    pointer_word[op][word] = true;
}

static void convert(unsigned op, unsigned k, uint32_t word, CmdUnion* cell)
{
    uint32_t host = 0;
    for (unsigned i = 0; i < field_count[op][k]; ++i) {
        Field f = fields[op][k][i];
        uint32_t mask = f.width == 32 ? UINT32_MAX : (1u << f.width) - 1u;
        host |= ((word >> (32u - f.shift - f.width)) & mask) << f.shift;
    }
    memcpy(cell, &host, 4);
    memcpy((uint8_t*) cell + 4, &word, 4);
}

/* Words consumed when execution reaches this command. ftAction_80071B50
 * consumes three words for behaviors 0..6 and 10..15 and one otherwise; the
 * footstep commands reach it on their original cursor unless bit 15 of a
 * material command is set. */
static unsigned execution_length(unsigned op, uint32_t word)
{
    unsigned behavior = (word >> 18) & 0xff;
    bool full = behavior <= 6 || (behavior >= 10 && behavior <= 15);
    if (op == 17) return full ? 3 : 1;
    if ((op == 54 || (op == 55 && !(word & 0x10000))) && !full)
        native_fail("unsupported data-dependent footstep command length");
    return native_command_length[op];
}

void native_script_image_init(const uint8_t* body, uint32_t size)
{
    if (!layout_ready) {
        native_command_layout_init();
        layout_ready = true;
    }
    if (!body || !size || size % 4 || image_body)
        native_fail("invalid fighter command image");
    image_cells = calloc(size / 4, sizeof(CmdUnion));
    image_roles = calloc(size / 4, 1);
    if (!image_cells || !image_roles) native_fail("fighter command image allocation failed");
    image_body = body;
    image_size = size;
}

static void decode_from(uint32_t offset)
{
    uint32_t stack[1024];
    unsigned depth = 0;
    stack[depth++] = offset;
    while (depth) {
        uint32_t at = stack[--depth];
        for (;;) {
            if (at % 4 || at > image_size - 4)
                native_fail("fighter command outside archive");
            uint32_t index = at / 4;
            if (image_roles[index] == ROLE_START) break;
            if (image_roles[index] != ROLE_NONE)
                native_fail("fighter command overlaps another command");
            uint32_t word = be32(image_body + at);
            unsigned op = word >> 26;
            if (!native_command_length[op])
                native_fail("unknown fighter command opcode");
            unsigned length = execution_length(op, word);
            if (length > (image_size - at) / 4)
                native_fail("fighter command truncated");
            for (unsigned k = 0; k < length; ++k) {
                if (image_roles[index + k] != ROLE_NONE)
                    native_fail("fighter command overlaps another command");
                uint32_t value = be32(image_body + at + 4 * k);
                if (pointer_word[op][k]) {
                    /* An unrelocated zero is the original NULL target: the
                     * cursor becomes NULL and the script ends. The cast-wide
                     * decode test checks this against relocation tables. */
                    image_roles[index + k] = ROLE_POINTER;
                    if (!value) {
                        image_cells[index + k].Command_07.ptr = NULL;
                        continue;
                    }
                    if (value % 4 || value > image_size - 4)
                        native_fail("fighter command target outside archive");
                    image_cells[index + k].Command_07.ptr = &image_cells[value / 4];
                    if (depth == sizeof(stack) / sizeof(*stack))
                        native_fail("fighter command graph too deep");
                    stack[depth++] = value;
                } else {
                    convert(op, k, value, &image_cells[index + k]);
                    image_roles[index + k] = k ? ROLE_DATA : ROLE_START;
                }
            }
            if (op == 0 || op == 6 || op == 7) break;
            at += 4 * length;
        }
    }
}

CmdUnion* native_script_decode(uint32_t offset)
{
    if (!image_body) native_fail("fighter command image not initialized");
    decode_from(offset);
    return &image_cells[offset / 4];
}

bool native_script_in_image(const CmdUnion* cell)
{
    return image_cells && cell >= image_cells && cell < image_cells + image_size / 4;
}

/* Original big-endian word of a decoded data or command cell. Cells copied
 * out of the image keep this half, as the original copies kept their words. */
uint32_t native_script_raw(const CmdUnion* cell)
{
    if (native_script_in_image(cell) &&
        image_roles[cell - image_cells] != ROLE_START &&
        image_roles[cell - image_cells] != ROLE_DATA)
        native_fail("raw read of undecoded or pointer command cell");
    uint32_t word;
    memcpy(&word, (const uint8_t*) cell + 4, 4);
    return word;
}

/* Execution and seeking may land only on decoded command starts. */
void native_script_check_cursor(const CmdUnion* cell)
{
    if (native_script_in_image(cell) && image_roles[cell - image_cells] != ROLE_START)
        native_fail("fighter command cursor outside decoded commands");
}

uint32_t native_script_offset(const CmdUnion* cell)
{
    if (!native_script_in_image(cell)) native_fail("fighter command cell outside image");
    return (uint32_t) (cell - image_cells) * 4;
}

/* Survey support for the cast-wide decode test; the simulator decodes one
 * fighter archive per process and never releases its image. */
void native_script_image_release(void)
{
    free(image_cells);
    free(image_roles);
    image_cells = NULL;
    image_roles = NULL;
    image_body = NULL;
    image_size = 0;
}

void native_script_image_survey(unsigned starts[64], uint32_t* pointers,
                                unsigned capacity, unsigned* pointer_count)
{
    *pointer_count = 0;
    for (uint32_t i = 0; image_roles && i < image_size / 4; ++i) {
        if (image_roles[i] == ROLE_START) ++starts[be32(image_body + 4 * i) >> 26];
        if (image_roles[i] == ROLE_POINTER && *pointer_count < capacity)
            pointers[(*pointer_count)++] = 4 * i;  /* word offset; value read by the test */
    }
}

/* Colour-overlay scripts (PlCo colour animations) share the command cell
 * format: opcodes 0..9 are the common commands, 21..23 forward to fighter
 * commands 10 (effect), 17 (sound) and 57, and 10..20 are colour/light
 * commands read through union ColorOverlay_x8_t. */
/* One decoded image per archive body: PlCo's common colour table and ItCo's
 * item colour table. */
typedef struct {
    const uint8_t* body;
    uint32_t size;
    CmdUnion* cells;
    uint8_t* roles;
} ColourImage;
static ColourImage colour_images[2];
static unsigned colour_image_count;
static Field colour_fields[3][MAX_FIELDS];
static unsigned char colour_field_count[3];
enum { COLOUR_UNK, COLOUR_ROT1, COLOUR_ROT2 };

static void colour_field(unsigned layout, const union ColorOverlay_x8_t* probe)
{
    uint32_t mask;
    memcpy(&mask, probe, 4);
    if (!mask) native_fail("invalid colour command field");
    colour_fields[layout][colour_field_count[layout]++] =
        (Field) {(unsigned char) __builtin_ctz(mask), (unsigned char) __builtin_popcount(mask)};
}

static void colour_layout_init(void)
{
    union ColorOverlay_x8_t u;
#define COLOUR_FIELD(layout, member) do { memset(&u, 0, sizeof u); u.member = -1; colour_field(layout, &u); } while (0)
    COLOUR_FIELD(COLOUR_UNK, unk.unk); COLOUR_FIELD(COLOUR_UNK, unk.timer);
    COLOUR_FIELD(COLOUR_ROT1, light_rot1.unk); COLOUR_FIELD(COLOUR_ROT1, light_rot1.x);
    COLOUR_FIELD(COLOUR_ROT1, light_rot1.yz);
    /* The dispatcher reads the opcode through unk.unk; light_rot2's first six
     * single-bit fields alias those opcode bits, so take the 6-bit field. */
    COLOUR_FIELD(COLOUR_ROT2, unk.unk); COLOUR_FIELD(COLOUR_ROT2, light_rot2.light_enable); COLOUR_FIELD(COLOUR_ROT2, light_rot2.x0_7);
    COLOUR_FIELD(COLOUR_ROT2, light_rot2.x); COLOUR_FIELD(COLOUR_ROT2, light_rot2.yz);
#undef COLOUR_FIELD
}

static void colour_convert(unsigned layout, uint32_t word, CmdUnion* cell)
{
    uint32_t host = 0;
    for (unsigned i = 0; i < colour_field_count[layout]; ++i) {
        Field f = colour_fields[layout][i];
        uint32_t mask = f.width == 32 ? UINT32_MAX : (1u << f.width) - 1u;
        host |= ((word >> (32u - f.shift - f.width)) & mask) << f.shift;
    }
    memcpy(cell, &host, 4);
    memcpy((uint8_t*) cell + 4, &word, 4);
}

/* lb_013B.c handlers: words consumed and the layout of each word
 * ('u' timer/opcode, '1'/'2' light rotation, 'c' GXColor bytes, '-' opcode only). */
static const char* const colour_words[11] = {
    "-", "u", "-", "2c", "-c", "uc", "1", "-", "-c", "uc", "-"};

void native_colour_image_init(const uint8_t* body, uint32_t size)
{
    if (!layout_ready) {
        native_command_layout_init();
        layout_ready = true;
    }
    if (!body || !size || colour_image_count == sizeof(colour_images) / sizeof(*colour_images))
        native_fail("invalid colour script image");
    for (unsigned i = 0; i < colour_image_count; ++i)
        if (colour_images[i].body == body) native_fail("duplicate colour script image");
    if (!colour_image_count) colour_layout_init();
    ColourImage* im = &colour_images[colour_image_count];
    im->cells = calloc(size / 4, sizeof(CmdUnion));
    im->roles = calloc(size / 4, 1);
    if (!im->cells || !im->roles) native_fail("colour script image allocation failed");
    im->body = body;
    im->size = size & ~3u;
    ++colour_image_count;
}

CmdUnion* native_colour_decode(const uint8_t* body, uint32_t offset)
{
    uint32_t stack[256];
    unsigned depth = 0;
    ColourImage* im = NULL;
    for (unsigned i = 0; i < colour_image_count; ++i)
        if (colour_images[i].body == body) im = &colour_images[i];
    if (!im) native_fail("colour script image not initialized");
    stack[depth++] = offset;
    while (depth) {
        uint32_t at = stack[--depth];
        for (;;) {
            if (at % 4 || at > im->size - 4) native_fail("colour command outside archive");
            uint32_t index = at / 4;
            if (im->roles[index] == ROLE_START) break;
            if (im->roles[index] != ROLE_NONE) native_fail("colour command overlaps another command");
            uint32_t word = be32(im->body + at);
            unsigned op = word >> 26, length;
            const char* words = NULL;
            if (op < 10 || op == 21 || op == 22 || op == 23) {
                unsigned command = op < 10 ? op : op == 21 ? 10 : op == 22 ? 17 : 57;
                length = execution_length(command, word);
                if (length > (im->size - at) / 4) native_fail("colour command truncated");
                for (unsigned k = 0; k < length; ++k) {
                    if (im->roles[index + k] != ROLE_NONE) native_fail("colour command overlaps another command");
                    uint32_t value = be32(im->body + at + 4 * k);
                    if (pointer_word[command][k]) {
                        im->roles[index + k] = ROLE_POINTER;
                        if (!value) { im->cells[index + k].Command_07.ptr = NULL; continue; }
                        if (value % 4 || value > im->size - 4) native_fail("colour command target outside archive");
                        im->cells[index + k].Command_07.ptr = &im->cells[value / 4];
                        if (depth == sizeof(stack) / sizeof(*stack)) native_fail("colour command graph too deep");
                        stack[depth++] = value;
                    } else {
                        convert(command, k, value, &im->cells[index + k]);
                        im->roles[index + k] = k ? ROLE_DATA : ROLE_START;
                    }
                }
            } else if (op <= 20) {
                words = colour_words[op - 10];
                length = (unsigned) strlen(words);
                if (length > (im->size - at) / 4) native_fail("colour command truncated");
                for (unsigned k = 0; k < length; ++k) {
                    if (im->roles[index + k] != ROLE_NONE) native_fail("colour command overlaps another command");
                    uint32_t value = be32(im->body + at + 4 * k);
                    CmdUnion* cell = &im->cells[index + k];
                    switch (words[k]) {
                    case 'c': memcpy(cell, im->body + at + 4 * k, 4); memcpy((uint8_t*) cell + 4, &value, 4); break;
                    case '1': colour_convert(COLOUR_ROT1, value, cell); break;
                    case '2': colour_convert(COLOUR_ROT2, value, cell); break;
                    default: colour_convert(COLOUR_UNK, words[k] == 'u' ? value : value & 0xfc000000u, cell); break;
                    }
                    im->roles[index + k] = k ? ROLE_DATA : ROLE_START;
                }
            } else {
                native_fail("unsupported colour script opcode");
            }
            /* End, return, goto and lb_80013BB0 (10) stop this path. */
            if (op == 0 || op == 6 || op == 7 || op == 10) break;
            at += 4 * length;
        }
    }
    return &im->cells[offset / 4];
}

/* Item scripts (it_802799E4) share the cell format with their own opcode
 * table: 0..9 are the common commands and 10..25 the it_803F22A8 handlers.
 * Handlers that read a word through a u8/u16/u32 cast of the cell read the
 * guest word kept in the cell's high half instead (whole_units.py patches
 * itanimlist.c). One image is kept per archive body, separate from the
 * fighter image. */
extern const unsigned char native_item_command_length[64];
void native_item_command_layout_init(void);
static Field item_fields[64][MAX_WORDS][MAX_FIELDS];
static unsigned char item_field_count[64][MAX_WORDS];
static bool item_pointer_word[64][MAX_WORDS];
static bool item_layout_ready;

void native_item_command_field(unsigned op, unsigned word, const CmdUnion* probe)
{
    uint32_t mask, high;
    memcpy(&mask, probe, 4);
    memcpy(&high, (const uint8_t*) probe + 4, 4);
    if (op >= 64 || word >= MAX_WORDS || !mask || high)
        native_fail("invalid generated item command field");
    unsigned shift = (unsigned) __builtin_ctz(mask), width = (unsigned) __builtin_popcount(mask);
    if (width < 32 && mask != (((1u << width) - 1u) << shift))
        native_fail("noncontiguous generated item command field");
    for (unsigned i = 0; i < item_field_count[op][word]; ++i) {
        Field f = item_fields[op][word][i];
        if (f.shift == shift && f.width == width) return;
        if (shift < f.shift + f.width && f.shift < shift + width)
            native_fail("conflicting generated item command field layouts");
    }
    if (item_field_count[op][word] == MAX_FIELDS) native_fail("generated item command field table full");
    item_fields[op][word][item_field_count[op][word]++] = (Field) {shift, width};
}

void native_item_command_pointer(unsigned op, unsigned word)
{
    if (op >= 64 || word >= MAX_WORDS) native_fail("invalid generated item command pointer");
    item_pointer_word[op][word] = true;
}

static void item_convert(unsigned op, unsigned k, uint32_t word, CmdUnion* cell)
{
    uint32_t host = 0;
    for (unsigned i = 0; i < item_field_count[op][k]; ++i) {
        Field f = item_fields[op][k][i];
        uint32_t mask = f.width == 32 ? UINT32_MAX : (1u << f.width) - 1u;
        host |= ((word >> (32u - f.shift - f.width)) & mask) << f.shift;
    }
    memcpy(cell, &host, 4);
    memcpy((uint8_t*) cell + 4, &word, 4);
}

/* it_8027978C (16) consumes three words for sub-opcodes 0..2, 10 and 11 and
 * two otherwise; the sub-opcode is bits 25..18 of the first word. */
static unsigned item_execution_length(unsigned op, uint32_t word)
{
    if (op != 16) return native_item_command_length[op];
    unsigned sub = (word >> 18) & 0xff;
    return sub <= 2 || sub == 10 || sub == 11 ? 3 : 2;
}

typedef struct { const uint8_t* body; uint32_t size; CmdUnion* cells; uint8_t* roles; } ItemImage;
static ItemImage item_images[4];

static unsigned item_script_max_bone(const ItemImage* image, uint32_t offset);

/* *max_bone receives the largest it_create_hitbox_0 bone the reachable
 * commands name, so the caller can check it against the article's model. */
CmdUnion* native_item_script_decode(const uint8_t* body, uint32_t size, uint32_t offset,
                                    unsigned* max_bone)
{
    if (!item_layout_ready) {
        native_item_command_layout_init();
        item_layout_ready = true;
    }
    ItemImage* image = NULL;
    for (unsigned i = 0; i < 4 && !image; ++i)
        if (item_images[i].body == body) image = &item_images[i];
        else if (!item_images[i].body) {
            if (!body || size < 4) native_fail("invalid item command image");
            item_images[i] = (ItemImage) {body, size & ~3u, calloc(size / 4, sizeof(CmdUnion)), calloc(size / 4, 1)};
            if (!item_images[i].cells || !item_images[i].roles) native_fail("item command image allocation failed");
            image = &item_images[i];
        }
    if (!image || image->size != (size & ~3u)) native_fail("unsupported item command image");
    uint32_t stack[256];
    unsigned depth = 0;
    stack[depth++] = offset;
    while (depth) {
        uint32_t at = stack[--depth];
        for (;;) {
            if (at % 4 || at > image->size - 4) native_fail("item command outside archive");
            uint32_t index = at / 4;
            if (image->roles[index] == ROLE_START) break;
            if (image->roles[index] != ROLE_NONE) native_fail("item command overlaps another command");
            uint32_t word = be32(body + at);
            unsigned op = word >> 26, length = op <= 25 ? item_execution_length(op, word) : 0;
            if (!length) native_fail("unknown item command opcode");
            if (length > (image->size - at) / 4) native_fail("item command truncated");
            for (unsigned k = 0; k < length; ++k) {
                if (image->roles[index + k] != ROLE_NONE) native_fail("item command overlaps another command");
                uint32_t value = be32(body + at + 4 * k);
                if (item_pointer_word[op][k]) {
                    image->roles[index + k] = ROLE_POINTER;
                    if (!value) { image->cells[index + k].Command_07.ptr = NULL; continue; }
                    if (value % 4 || value > image->size - 4) native_fail("item command target outside archive");
                    image->cells[index + k].Command_07.ptr = &image->cells[value / 4];
                    if (depth == sizeof(stack) / sizeof(*stack)) native_fail("item command graph too deep");
                    stack[depth++] = value;
                } else {
                    item_convert(op, k, value, &image->cells[index + k]);
                    image->roles[index + k] = k ? ROLE_DATA : ROLE_START;
                }
            }
            if (op == 0 || op == 6 || op == 7) break;
            at += 4 * length;
        }
    }
    *max_bone = item_script_max_bone(image, offset);
    return &image->cells[offset / 4];
}

/* Decoding stops at commands decoded earlier, so scripts shared between
 * states or articles are rescanned here over the finished image. */
static unsigned item_script_max_bone(const ItemImage* image, uint32_t offset)
{
    uint8_t* seen = calloc(image->size / 4, 1);
    uint32_t stack[256];
    unsigned depth = 0, max_bone = 0;
    if (!seen) native_fail("item command scan allocation failed");
    stack[depth++] = offset / 4;
    while (depth) {
        uint32_t at = stack[--depth];
        while (!seen[at]) {
            seen[at] = 1;
            uint32_t word = be32(image->body + 4 * at);
            unsigned op = word >> 26, length = item_execution_length(op, word);
            if (image->roles[at] != ROLE_START) native_fail("item command scan left decoded commands");
            if (op == 11 && ((word >> 13) & 127) > max_bone) max_bone = (word >> 13) & 127;
            for (unsigned k = 1; k < length; ++k)
                if (item_pointer_word[op][k] && image->cells[at + k].Command_07.ptr) {
                    if (depth == sizeof(stack) / sizeof(*stack)) native_fail("item command graph too deep");
                    stack[depth++] = (uint32_t) ((CmdUnion*) image->cells[at + k].Command_07.ptr - image->cells);
                }
            if (op == 0 || op == 6 || op == 7) break;
            at += length;
        }
    }
    free(seen);
    return max_bone;
}
