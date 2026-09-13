/* Host ABI/RNG probe. Uses unchanged repository headers and RNG source. */
#include <sysdolphin/baselib/archive.h>
#include <sysdolphin/baselib/random.h>
#include <stdio.h>

int main(void)
{
    unsigned int endian = 1;
    int i;
    printf("u32=%zu s32=%zu pointer=%zu archive_header=%zu archive=%zu little_endian=%d\n",
           sizeof(u32), sizeof(s32), sizeof(void*), sizeof(HSD_ArchiveHeader),
           sizeof(HSD_Archive), *(unsigned char*) &endian);
    *seed_ptr = 1;
    for (i = 0; i < 8; i++) {
        s32 value = HSD_Rand();
        printf("%llu %lld\n", (unsigned long long) *seed_ptr,
               (long long) value);
    }
    return 0;
}
