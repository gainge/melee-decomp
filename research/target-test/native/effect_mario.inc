/* Mario bank1: particle scripts are gameplay-relevant through shared RNG.
 * The hand-flash model has only transform/visibility/material tracks. */
static void native_mario_effect_prepare(FILE* file)
{
    u8 header[12];
    if(fread(header,1,12,file)!=12||memcmp(header,"BTTFXMR1",8))native_fail("invalid Mario effect footer");
    u32 size=(u32)header[8]|(u32)header[9]<<8|(u32)header[10]<<16|(u32)header[11]<<24;
    if(size!=77916)native_fail("unsupported Mario effect archive size");
    u8* body=HSD_MemAlloc(size);if(fread(body,1,size,file)!=size)native_fail("truncated Mario effect archive");
    if(be32(body)!=64||be32(body+4)!=1792||be32(body+64)!=0x420001||be32(body+68)!=1000||be32(body+72)!=14||be32(body+1792)!=6)native_fail("unsupported Mario effect bank layout");
    static HSD_PSCmdList* bank_commands[1014];
    static HSD_PSTexGroup* bank_textures[6];
    for(unsigned index=1001;index<=1007;++index){
        unsigned off=64+be32(body+76+4*(index-1000)),end=64+be32(body+80+4*(index-1000));
        if(off>size-60||end>1792||end<off+60)native_fail("invalid Mario particle extent");
        u8* memory=HSD_MemAlloc(end-off);memcpy(memory,body+off,end-off);
        HSD_PSCmdList* desc=(void*)memory;
        desc->type=be16(body+off);desc->texGroup=be16(body+off+2);desc->genLife=be16(body+off+4);desc->life=be16(body+off+6);desc->kind=be32(body+off+8)|0x08000000;
        for(unsigned j=12;j<60;j+=4){u32 word=be32(body+off+j);memcpy(memory+j,&word,4);if(!isfinite(*(float*)(memory+j)))native_fail("nonfinite Mario particle attribute");}
        if(desc->type||desc->texGroup>=6)native_fail("unsupported Mario particle type/texture");
        bank_commands[index]=desc;
    }
    for(unsigned i=0;i<6;++i){
        unsigned off=1792+be32(body+1796+4*i);
        if(off>size-24)native_fail("Mario texture metadata outside archive");
        HSD_PSTexGroup* tex=HSD_MemAlloc(sizeof(*tex));memset(tex,0,sizeof(*tex));
        tex->num=be32(body+off);tex->fmt=be32(body+off+4);tex->tlutfmt=be32(body+off+8);tex->width=be32(body+off+12);tex->height=be32(body+off+16);tex->palnum=be16(body+off+20);tex->palflag=be16(body+off+22);
        if(!tex->num||!tex->width||!tex->height||tex->palflag)native_fail("unsupported Mario texture metadata");bank_textures[i]=tex;
    }
    /* Verify the omitted model1000 graph contains no particle/event channel.
     * Its two joints and material tracks affect drawing only. */
    if(be32(body+12)!=72712||be32(body+16)!=73020||be32(body+20)!=73160||be32(body+24))native_fail("unsupported Mario hand-flash model");
    for(unsigned i=0;i<2;++i){
        unsigned node=73020+20*i;
        if(be32(body+node)!=(i?0:73040)||be32(body+node+4)||be32(body+node+12))native_fail("unsupported hand-flash animation topology");
        unsigned ao=be32(body+node+8);if(!ao)continue;
        if(ao>size-16||be32(body+ao+12))native_fail("unsupported hand-flash AObj binding");
        unsigned fo=be32(body+ao+8),count=0;
        while(fo){if(++count>32||fo>size-20||body[fo+12]<1||body[fo+12]>12)native_fail("hand-flash model has non-display event");fo=be32(body+fo);}
    }
    psCmdListArray[1]=1014;ptclref_804D0E5C[1]=bank_commands;psTexGroupArray[1]=bank_textures;
}
