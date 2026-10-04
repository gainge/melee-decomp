/* MWCC expands MSL's extern inline sqrtf (src/MSL/math_ppc.h) at every call
 * site: frsqrte, three double Newton steps with a fused 3 - x*g*g, then frsp.
 * The result is not a correctly rounded square root. sqrtf_accurate adds a
 * fourth step; build_skeleton.py routes it through placeholder.h. */
float native_msl_sqrtf(float);
float native_msl_sqrtf_accurate(float);
#define sqrtf(x) native_msl_sqrtf(x)
