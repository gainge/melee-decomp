"""Use SDK C alternatives with proved matrix/vector and normalization order.

Other SDK operations remain C alternatives; this is not a complete PS backend.
Generated definitions retain original source locations.
"""
import re

FUNCTIONS = {
    'mtx.c': ['C_MTXIdentity', 'C_MTXCopy', 'C_MTXConcat', 'C_MTXScale',
              'C_MTXQuat', 'C_MTXRotAxisRad', 'C_MTXRotTrig', 'C_MTXTranspose'],
    'vec.c': ['C_VECAdd', 'C_VECSubtract', 'C_VECScale', 'C_VECNormalize',
              'C_VECDotProduct', 'C_VECCrossProduct', 'C_VECSquareMag', 'C_VECMag'],
    'mtxvec.c': ['C_MTXMultVec'],
}


def definition(source, name):
    # Mask comments and strings so braces in either cannot change the span.
    pattern = r'/\*[\s\S]*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''
    masked = re.sub(pattern, lambda m: ''.join('\n' if c == '\n' else ' ' for c in m[0]), source)
    match = re.search(r'^(?:(?:static|inline)\s+)*(?:struct\s+)?[A-Za-z_][A-Za-z_0-9]*\s*\*?\s*'
                      + name + r'\s*\([^;]*?\)\s*\{', masked, re.M)
    if not match:
        # A unit-local type (`typedef struct T {...} name;`), which data the
        # unit defines can depend on.
        typedef = re.search(r'^typedef\s+(?:struct|union|enum)\b[^;{}]*\{', masked, re.M)
        while typedef:
            depth, end = 1, typedef.end()
            while depth and end < len(masked):
                depth += (masked[end] == '{') - (masked[end] == '}')
                end += 1
            close = re.match(r'\s*' + name + r'\s*;', masked[end:])
            if close:
                start = typedef.start()
                return source[start:end + close.end()], source.count('\n', 0, start) + 1
            typedef = re.compile(r'^typedef\s+(?:struct|union|enum)\b[^;{}]*\{', re.M).search(masked, end)
        # A top-level data definition (`/* addr */ Vec3 const name = {...};`,
        # its comment masked to blanks) through the semicolon that closes it,
        # or a tentative one without an initializer (`struct T name;`).
        data = re.search(r'^[ \t]*(?!extern\b)[A-Za-z_][^;(){}=\n]*\b' + name
                         + r'\s*(?:\[[^\]]*\]\s*)*(?==|;)', masked, re.M)
        if not data:
            raise ValueError(f'missing SDK C implementation: {name}')
        start, end, depth = data.start(), data.end(), 0
        while end < len(masked) and (depth or masked[end] != ';'):
            depth += (masked[end] == '{') - (masked[end] == '}')
            end += 1
        return source[start:end + 1], source.count('\n', 0, start) + 1
    start = match.start()
    depth = 1
    end = match.end()
    while depth and end < len(masked):
        depth += (masked[end] == '{') - (masked[end] == '}')
        end += 1
    if depth:
        raise ValueError(f'unterminated SDK C implementation: {name}')
    # Upstream names function-local structs and defines them directly above
    # their sole user; a body extracted without them no longer compiles.
    while True:
        head = masked[:start].rstrip()
        if not head.endswith('};'):
            break
        depth, pos = 0, len(head) - 2
        while pos >= 0:
            depth += (head[pos] == '}') - (head[pos] == '{')
            if depth == 0:
                break
            pos -= 1
        line_start = head.rfind('\n', 0, max(pos, 0)) + 1
        decl = re.fullmatch(r'struct\s+(\w+)\s*', head[line_start:max(pos, 0)])
        if pos < 0 or not decl \
                or not re.search(r'\bstruct\s+' + decl[1] + r'\b', masked[start:end]):
            break
        start = line_start
    return source[start:end], source.count('\n', 0, start) + 1


def enter(body, text):
    """Insert `text` after the opening brace of the function in `body`.

    `definition` may prepend struct definitions, whose braces must be skipped.
    """
    header = re.search(r'^\w[^;{}]*\([^;{}]*\)\s*\{', body, re.M)
    if not header:
        raise ValueError('function header not found in extracted body')
    return body[:header.end()] + text + body[header.end():]


def generate(root, output):
    chunks = ['/* Generated from the SDK C alternatives, not copied math. */',
              '#include <dolphin.h>', '#include <math.h>',
              '#include <sysdolphin/baselib/debug.h>',
              '#undef ASSERTMSGLINE',
              '#define ASSERTMSGLINE(line, cond, msg) HSD_ASSERTMSG(line, cond, msg)']
    for names in FUNCTIONS.values():
        chunks += [f'#define {name} PS{name[2:]}' for name in names]
    chunks.append('/* Gekko estimate table, pinned in retained Dolphin5.0-21460 executable\n * SHA2567a9841c862e076403edce5ca13d8ff985a70a80293baa38c825d22c685b157d2,\n * fileoffset15983472; tableSHA256c2a969c735c0d79a21cd55497c86baa819ffd4c526e760eb8cfb38a73320c41b. */\n#include <stdint.h>\n#include <string.h>\ndouble native_frsqrte_estimate(double magnitude)\n{\n    static const int32_t estimates[32][2]={\n        {27781120,-1384},\n        {24950784,-1267},\n        {22358016,-1165},\n        {19972096,-1077},\n        {17768448,-999},\n        {15724544,-930},\n        {13819904,-869},\n        {12042240,-814},\n        {10375168,-764},\n        {8810496,-720},\n        {7335936,-680},\n        {5945344,-643},\n        {4628480,-609},\n        {3381248,-579},\n        {2197504,-550},\n        {1071104,-523},\n        {67084288,-1956},\n        {63082496,-1792},\n        {59416576,-1648},\n        {56041472,-1522},\n        {52924416,-1412},\n        {50032640,-1316},\n        {47341568,-1228},\n        {44826624,-1150},\n        {42471424,-1082},\n        {40259584,-1018},\n        {38174720,-962},\n        {36204544,-910},\n        {34344960,-862},\n        {32579584,-818},\n        {30904320,-778},\n        {29310976,-742},\n    };\n    if(!(magnitude>0.0)||!isfinite(magnitude))native_fail("unsupported reciprocal square root magnitude");\n    uint64_t bits;memcpy(&bits,&magnitude,8);\n    unsigned exponent=(bits>>52)&2047;\n    if(!exponent||exponent==2047)native_fail("unsupported reciprocal square root exponent");\n    uint64_t fraction=bits&UINT64_C(0xfffffffffffff);\n    unsigned index=((exponent&1)<<15)|(fraction>>37);\n    unsigned segment=index>>11,within=index&2047;\n    int64_t mantissa=estimates[segment][0]+(int64_t)estimates[segment][1]*within;\n    bits=((uint64_t)(1534-((exponent+1)>>1))<<52)|((uint64_t)mantissa<<26);\n    double result;memcpy(&result,&bits,8);return result;\n}\n')
    chunks.append(r"""/* Gekko reciprocal estimate (fres) as the reference Dolphin computes it; table
 * pinned in the same retained executable, file offset 15983728, table SHA256
 * 901a2ce99f4a30a883da456629dcac7f9a1650d884aa92ce13b80800c1146eda. */
double native_fres_estimate(double value)
{
    static const int32_t estimates[32][2]={
        {8386560,993},{7878656,935},{7399936,881},{6948864,832},
        {6522880,787},{6119936,746},{5738496,708},{5376000,672},
        {5031936,639},{4704768,609},{4392960,581},{4096000,554},
        {3812352,530},{3540992,507},{3281920,485},{3033600,465},
        {2795520,446},{2567168,428},{2348544,411},{2137600,395},
        {1935360,380},{1740800,366},{1551872,347},{1374208,347},
        {1197056,323},{1031680,323},{866304,301},{712192,301},
        {558080,282},{413696,282},{269312,264},{134144,262},
    };
    uint64_t bits;memcpy(&bits,&value,8);
    uint64_t sign=bits&UINT64_C(0x8000000000000000),exponent=bits&(UINT64_C(0x7ff)<<52);
    /* Zero, infinity, NaN and out-of-range magnitudes take separate paths. */
    if(exponent<(UINT64_C(895)<<52)||exponent>=(UINT64_C(1149)<<52))
        native_fail("unsupported reciprocal estimate magnitude");
    unsigned index=(unsigned)((bits&UINT64_C(0xfffffffffffff))>>37);
    int64_t mantissa=estimates[index/1024][0]-(estimates[index/1024][1]*(int64_t)(index%1024)+1)/2;
    bits=sign|((UINT64_C(0x7fd)<<52)-exponent)|((uint64_t)mantissa<<29);
    double result;memcpy(&result,&bits,8);return result;
}""")
    sources = []
    for filename, names in FUNCTIONS.items():
        path = 'libs/dolphin/src/dolphin/mtx/' + filename
        sources.append(path)
        source = (root / path).read_text()
        for name in names:
            body, line = definition(source, name)
            if name=='C_MTXRotTrig': body=body.replace('FALSE','0')
            if name=='C_MTXConcat':
                # Original PSMTXConcat80342204: x multiply, y/z fused
                # additions, then Unit01*[translation] for the last pair.
                body = r'''void C_MTXConcat(Mtx a, Mtx b, Mtx ab) {
    ASSERTMSGLINE(0x128,a,"MTXConcat(): NULL MtxPtr 'a'");
    ASSERTMSGLINE(0x129,b,"MTXConcat(): NULL MtxPtr 'b'");
    ASSERTMSGLINE(0x12A,ab,"MTXConcat(): NULL MtxPtr 'ab'");
    Mtx av,bv,result;
    memcpy(av,a,sizeof(av));memcpy(bv,b,sizeof(bv));
    for(unsigned row=0;row<3;++row)for(unsigned col=0;col<4;++col){
        f32 value=av[row][0]*bv[0][col];
        value=fmaf(bv[1][col],av[row][1],value);
        value=fmaf(bv[2][col],av[row][2],value);
        if(col>=2)value=fmaf(col==3?1.f:0.f,av[row][3],value);
        result[row][col]=value;
    }
    memcpy(ab,result,sizeof(result));
}'''
            if name=='C_VECMag':
                # Original PSVECMag is paired-single assembly with one fnmsubs
                # refinement, not MSL sqrtf; keep it off the MSL routing.
                if body.count('return sqrtf(')!=1:raise ValueError('C_VECMag square root changed')
                body=body.replace('return sqrtf(','return (sqrtf)(')
            if name=='C_VECNormalize':
                body = r'''void C_VECNormalize(Vec* src, Vec* dst) {
    HSD_ASSERT(0x127,src);HSD_ASSERT(0x128,dst);
    f32 x=src->x,y=src->y,z=src->z;
    f32 xx=x*x,yy=y*y,sum=fmaf(z,z,xx)+yy;
    double estimate=native_frsqrte_estimate(sum);
    /* Original 80342DD8 fmuls retains frA's estimate precision and rounds
     * only frC's mantissa to 25 bits before the single-result multiply. */
    uint64_t multiplier_bits;memcpy(&multiplier_bits,&estimate,8);
    multiplier_bits=(multiplier_bits&UINT64_C(0xfffffffff8000000))+(multiplier_bits&UINT64_C(0x08000000));
    double multiplier;memcpy(&multiplier,&multiplier_bits,8);
    f32 square=(f32)(estimate*multiplier),half=(f32)(estimate*0.5);
    /* 80342DE0 fnmsubs, then fmuls and paired scalar multiplies. */
    f32 correction=fmaf(-square,sum,3.0f),inverse=correction*half;
    Vec result={x*inverse,y*inverse,z*inverse};*dst=result;
}'''
                line=93
            if name=='C_MTXQuat':
                # Original PSMTXQuat (mtx.c): paired-single lanes, with the
                # normalization 2/|q|^2 from fres and one Newton step rather
                # than a division. Each ps_madd/ps_msub/ps_nmsub lane is one
                # fused operation; ps_sum0/ps_sum1 add a pair of lanes.
                body = r"""void C_MTXQuat(Mtx m, QuaternionPtr q) {
    ASSERTMSGLINE(0x5C9,m,"MTXQuat():  NULL MtxPtr 'm' ");
    ASSERTMSGLINE(0x5CA,q,"MTXQuat():  NULL QuaternionPtr 'q' ");
    f32 x=q->x,y=q->y,z=q->z,w=q->w;
    f32 xx=x*x,yy=y*y;                          /* ps_mul tmp2 */
    f32 sum0=fmaf(z,z,xx),sum1=fmaf(w,w,yy);    /* ps_madd tmp4 */
    f32 zz=z*z;                                 /* ps_mul tmp3 */
    f32 magnitude=sum0+sum1;                    /* ps_sum0 scale */
    f32 yw=y*w,xw=x*w;                          /* ps_muls1 tmp7 */
    double estimate=native_fres_estimate(magnitude);
    f32 diag_xz=sum0,diag_yz=zz+yy;             /* ps_sum1 tmp4 */
    f32 scale=-(f32)fma((double)magnitude,estimate,-2.0); /* ps_nmsub */
    f32 zw=z*w,ww=w*w;                          /* ps_muls1 tmp6 */
    scale=(f32)(estimate*scale);                /* ps_mul */
    f32 diag_xy=xx+yy;                          /* ps_sum0 tmp2 */
    scale=scale*2.0f;                           /* fmuls */
    f32 xy_zw=fmaf(x,y,zw),yx_ww=fmaf(y,x,ww);  /* ps_madd tmp8 (lane 1 unused) */
    f32 xy_mzw=fmaf(x,y,-zw);                   /* ps_msub tmp6 */
    f32 m22=-fmaf(diag_xy,scale,-1.0f);         /* ps_nmsub tmp2 */
    f32 m11=-fmaf(diag_xz,scale,-1.0f),m00=-fmaf(diag_yz,scale,-1.0f); /* ps_nmsub tmp4 */
    f32 xz_yw=fmaf(x,z,yw),yz_xw=fmaf(y,z,xw);  /* ps_madds0 tmp5 */
    f32 xz_myw=-fmaf(yw,2.0f,-xz_yw),yz_mxw=-fmaf(xw,2.0f,-yz_xw); /* ps_nmsub tmp7 */
    (void)yx_ww;
    m[0][0]=m00;m[0][1]=xy_mzw*scale;m[0][2]=xz_yw*scale;m[0][3]=0;
    m[1][0]=xy_zw*scale;m[1][1]=m11;m[1][2]=yz_mxw*scale;m[1][3]=0;
    m[2][0]=xz_myw*scale;m[2][1]=yz_xw*scale;m[2][2]=m22;m[2][3]=0;
}"""
            if name=='C_MTXMultVec':
                # Original mtxvec.c:27 ps_mul -> ps_madd -> ps_sum0 per row.
                # Pair z with implicit 1; read source before writing for src==dst.
                body = r'''void C_MTXMultVec(Mtx m, Vec* src, Vec* dst) {
    HSD_ASSERT(0x39,m);HSD_ASSERT(0x3A,src);HSD_ASSERT(0x3B,dst);
    f32 x=src->x,y=src->y,z=src->z;Vec result;
    result.x=fmaf(m[0][2],z,m[0][0]*x)+fmaf(m[0][3],1.0f,m[0][1]*y);
    result.y=fmaf(m[1][2],z,m[1][0]*x)+fmaf(m[1][3],1.0f,m[1][1]*y);
    result.z=fmaf(m[2][2],z,m[2][0]*x)+fmaf(m[2][3],1.0f,m[2][1]*y);
    *dst=result;
}'''
                line=27
            chunks.extend([f'#line {line} "{path}"', body])
    chunks.append('''#line 11 "src/MSL/math_ppc.h"
static float native_msl_newton_sqrtf(float x, unsigned steps)
{
    if(!(x>0.0f))return x;
    double value=x,guess=native_frsqrte_estimate(value);
    for(unsigned step=0;step<steps;++step)guess=(0.5*guess)*fma(-value,guess*guess,3.0);
    return (float)(value*guess);
}
/* Three steps from the estimate give the correctly rounded root of every positive finite float
 * (test_sqrt.py tries them all), which is what the host's instruction gives. */
float native_msl_sqrtf(float x)
{
    if(!(x>0.0f)||x>3.40282347e38f)return native_msl_newton_sqrtf(x,3);
    return __builtin_sqrtf(x);
}
float native_msl_sqrtf_accurate(float x){return native_msl_newton_sqrtf(x,4);}''')
    # MSL math.h's inline fmodf, as MWCC emits it out of line: the s64 quotient
    # goes through __cvt_dbl_usll (truncating, saturating, sign-applied) and
    # __cvt_sll_flt (round to double, then frsp), and the result is one fnmsubs.
    path = 'src/MSL/math.h'
    body, line = definition((root / path).read_text(), 'fmodf')
    for old, new in (('static inline float fmodf(', 'float native_msl_fmodf('),
                     ('quotient = a / b;', 'quotient = native_cvt_dbl_usll(a / b);'),
                     ('return a - b * quotient;', 'return fmaf(-b, (float) (double) quotient, a);')):
        if body.count(old) != 1:
            raise ValueError(f'original MSL fmodf changed: {old}')
        body = body.replace(old, new)
    chunks.extend([r'''static s64 native_cvt_dbl_usll(double x)
{
    uint64_t bits;memcpy(&bits,&x,8);
    int exponent=(int)((bits>>52)&2047),shift=exponent-1075;
    if(exponent<1023)return 0;
    if(shift>10)return (bits>>63)?(s64)0x8000000000000000ULL:(s64)0x7FFFFFFFFFFFFFFFLL;
    uint64_t value=(bits&UINT64_C(0xfffffffffffff))|(UINT64_C(1)<<52);
    value=shift>=0?value<<shift:value>>-shift;
    return (bits>>63)?-(s64)value:(s64)value;
}''', f'#line {line} "{path}"', body])
    path='libs/dolphin/src/dolphin/mtx/mtx.c'
    body,line=definition((root/path).read_text(),'MTXRotRad')
    chunks.extend(['f32 native_msl_sinf(f32),native_msl_cosf(f32);', '#define sinf native_msl_sinf', '#define cosf native_msl_cosf', f'#line {line} "{path}"',body])
    # The SDK has no C alternative for this assembly-only primitive.
    chunks += ['#line 1 "native_translation_matrix"',
               'void PSMTXTrans(Mtx m, f32 x, f32 y, f32 z) {',
               '    PSMTXIdentity(m); m[0][3] = x; m[1][3] = y; m[2][3] = z;', '}']
    output.write_text('\n'.join(chunks) + '\n')
    return sources
