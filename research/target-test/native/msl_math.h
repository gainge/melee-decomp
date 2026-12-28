/* Original math entry points for skeleton units; host libm results differ.
 * MWCC expands MSL's extern inline sqrtf (src/MSL/math_ppc.h) at every call
 * site: frsqrte, three double Newton steps with a fused 3 - x*g*g, then frsp.
 * sqrtf_accurate adds a fourth step; math_runtime.py routes it through
 * placeholder.h. The host's instruction stands in for the plain one's steps, equal
 * on every float (test_sqrt.py). sinf/cosf/tanf are MSL trigf (numeric_math.py); atan2f, acosf,
 * asinf and atanf are Melee's lbtrigf.c, compiled whole; expf and powf are
 * Melee's lb_00CE.c series; fmodf is MSL's math.h inline (sdk_math.py). The
 * generated placeholder.h maps __frsqrte to the Gekko estimate. The sinf/cosf
 * definitions match the per-unit routing some generated sources declare. */
float native_msl_sqrtf(float);
float native_msl_sqrtf_accurate(float);
float native_msl_sinf(float), native_msl_cosf(float), native_msl_tanf(float);
float native_lb_atan2f(float, float), native_lb_acosf(float), native_lb_asinf(float),
    native_lb_atanf(float);
float native_lb_expf(float), native_lb_powf(float, float), native_msl_fmodf(float, float);
double native_frsqrte_estimate(double);
#define sqrtf(x) native_msl_sqrtf(x)
#define sinf native_msl_sinf
#define cosf native_msl_cosf
#define tanf(x) native_msl_tanf(x)
#define atan2f(y, x) native_lb_atan2f(y, x)
#define acosf(x) native_lb_acosf(x)
#define asinf(x) native_lb_asinf(x)
#define atanf(x) native_lb_atanf(x)
#define expf(x) native_lb_expf(x)
#define powf(x, y) native_lb_powf(x, y)
#define fmodf(x, y) native_msl_fmodf(x, y)
