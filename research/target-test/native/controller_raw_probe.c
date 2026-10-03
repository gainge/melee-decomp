/* Standalone original controller component; no gameplay qualification. */
#include "host.h"
#include <stdio.h>
#include <stdlib.h>
#include <dolphin/os.h>
void native_raw_prepare(FILE*,unsigned);
unsigned native_raw_count(void);
void native_raw_step(unsigned);
void native_raw_emit(unsigned);
void native_raw_close(void);
void native_fail(const char* message) { fprintf(stderr,"%s\n",message);exit(2); }
BOOL OSDisableInterrupts(void) { return false; }
BOOL OSRestoreInterrupts(BOOL enabled) { return enabled; }
int main(void) {
    native_raw_prepare(stdin,0);
    for(unsigned t=1;t<=native_raw_count();t++){native_raw_step(t);native_raw_emit(t);}
    native_raw_close();return 0;
}
