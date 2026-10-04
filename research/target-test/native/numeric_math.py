"""Original MSL trig and Gekko FMA order for proved gameplay math consumers."""
import re
from sdk_math import definition


def trig_source(root):
    path='src/MSL/trigf.c';text=(root/path).read_text()
    data=(root/'src/MSL/math_data.c').read_text()
    chunks=['#include <math.h>','#include <string.h>']
    for name,source in [('__sincos_on_quadrant',data),('__sincos_poly',data),('tmp_float',text)]:
        table=re.search(r'const\s+(?:f32|float)\s+'+name+r'\[\]\s*=\s*\{[^}]+\};',source).group()
        chunks.append('static '+table)
    chunks.append('static f32 __four_over_pi_m1[4];\nstatic bool native_msl_tables_initialized;')
    init,line=definition(text,'__sinit_trigf_c')
    chunks += [f'#line {line} "{path}"',init]
    for name in ['sinf','cosf']:
        body,line=definition(text,name)
        body=body.replace(name+'(', 'native_msl_'+name+'(',1)
        body=body.replace('    z = (2.0f / (f32) M_PI) * x;', '''    /* Source ctor values; no RNG or gameplay state. */
    if(!native_msl_tables_initialized){__sinit_trigf_c();native_msl_tables_initialized=true;}
    if(!isfinite(x)||fabsf(x)>1000000.0f)native_fail("unsupported MSL trig argument range");
    u32 bits;memcpy(&bits,&x,4);
    z = (2.0f / (f32) M_PI) * x;''')
        body=body.replace('(__HI(x) & 0x80000000)', '(bits & 0x80000000)')
        body=re.sub(r'    y = x - n \* 2[\s\S]*?__four_over_pi_m1\[3\] \* x;', '''    y = x - n * 2;
    for(unsigned k=0;k<4;++k)y=fmaf(__four_over_pi_m1[k],x,y);''',body)
        body=body.replace('fabsf__Ff(y)', 'fabsf(y)').replace('__epsilon','3.45266983e-4f')
        if name=='sinf':
            body=body.replace('return __sincos_on_quadrant[n] +\n               (__sincos_on_quadrant[n + 1] * y * __sincos_poly[9]);','return fmaf(__sincos_poly[9],__sincos_on_quadrant[n+1]*y,__sincos_on_quadrant[n]);')
        else:
            body=body.replace('return __sincos_on_quadrant[n + 1] - y * __sincos_on_quadrant[n];','return -fmaf(y,__sincos_on_quadrant[n],-__sincos_on_quadrant[n+1]);')
        even='fmaf(ysq,fmaf(ysq,fmaf(ysq,fmaf(__sincos_poly[0],ysq,__sincos_poly[2]),__sincos_poly[4]),__sincos_poly[6]),__sincos_poly[8])'
        odd='fmaf(ysq,fmaf(ysq,fmaf(ysq,fmaf(__sincos_poly[1],ysq,__sincos_poly[3]),__sincos_poly[5]),__sincos_poly[7]),__sincos_poly[9])'
        bodies=list(re.finditer(r'        z = [\s\S]*?;\n',body))
        assert len(bodies)==2
        for match in reversed(bodies):
            expression=even if '__sincos_poly[0]' in match[0] else ('-'+odd+' * y' if name=='cosf' else odd+' * y')
            body=body[:match.start()]+'        z = '+expression+';\n'+body[match.end():]
        chunks += [f'#line {line} "{path}"',body]
    # MSL tanf divides the sin__Ff/cos__Ff wrappers, which forward to sinf/cosf.
    tan_path='src/MSL/math_1.c'
    body,line=definition((root/tan_path).read_text(),'tanf')
    if body.count('sin__Ff(x) / cos__Ff(x)')!=1:raise ValueError('original MSL tanf changed')
    body=body.replace('tanf(','native_msl_tanf(',1).replace('sin__Ff(x) / cos__Ff(x)','native_msl_sinf(x) / native_msl_cosf(x)')
    chunks += [f'#line {line} "{tan_path}"',body]
    return '\n'.join(chunks)+'\n'


def hermite_body(text):
    body,line=definition(text,'splGetHelmite')
    start=body.index('    return (d1 *')
    body=body[:start]+'''    /* Original 80378A80..80378A8C: one multiply, three fmadds. */
    f32 result = p1 * (-_2t3_T3 + _3t2_T2);
    result = fmaf(p0,1.0f+(_2t3_T3-_3t2_T2),result);
    result = fmaf(d0,time+((t3_T2-t2_T)-t2_T),result);
    return fmaf(d1,t3_T2-t2_T,result);
}'''
    return body,line


def fobj_source(root):
    """Retain FObj parsing/state updates; restore the original LIN fmadds."""
    path = 'src/sysdolphin/baselib/fobj.c'
    text = (root / path).read_text()
    expression = 'fobjdata.fv = fobj->d0 * fobj->time + fobj->p0;'
    if text.count(expression) != 1:
        raise ValueError('original FObj LIN expression changed')
    text = text.replace(expression, '/* Original 8036AF98: fmadds; one single rounding. */\n'
                                   '        fobjdata.fv = fmaf(fobj->d0, fobj->time, fobj->p0);')
    text = re.sub(r'#include "([^"]+)"', r'#include <sysdolphin/baselib/\1>', text)
    return '#include <math.h>\n#line 1 "' + path + '"\n' + text


def preserve_srt_fma(text):
    """Restore four original HSD_MtxSRT scalar fused cross terms."""
    body, _ = definition(text, 'HSD_MtxSRT')
    replacement = body
    # Original8037A388/A38C/A3B4/A3B8 fuse the outer multiply/add;
    # inner products and the final scale multiplies round separately.
    expressions = {
        '((cosZ * (sinX * sinY)) - (cosX * sinZ))':
            'fmaf(cosZ,sinX*sinY,-(cosX*sinZ))',
        '((sinZ * (sinX * sinY)) + (cosX * cosZ))':
            'fmaf(sinZ,sinX*sinY,cosX*cosZ)',
        '((cosZ * (cosX * sinY)) + (sinX * sinZ))':
            'fmaf(cosZ,cosX*sinY,sinX*sinZ)',
        '((sinZ * (cosX * sinY)) - (sinX * cosZ))':
            'fmaf(sinZ,cosX*sinY,-(sinX*cosZ))',
    }
    for original, fused in expressions.items():
        if replacement.count(original) != 1:
            raise ValueError('original HSD_MtxSRT cross term changed')
        replacement = replacement.replace(original, fused)
    return text.replace(body, replacement, 1)
