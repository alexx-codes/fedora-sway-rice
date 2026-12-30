#version 440
// Glasswing's glass: frosted wallpaper seen through a slab with a curved rim.
// Sway cannot give a layer surface the pixels behind it, so the wallpaper is
// sampled at the panel's own screen position instead.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 itemSize;     // shader item, including the shadow margin
    vec2 origin;       // screen position of the shader item
    vec2 screenSize;
    float imgAspect;
    float radius;
    float pad;
    float frost;       // blur radius, px
    float bend;        // rim refraction, px
    vec4 tint;         // rgb + base strength
};
layout(binding = 1) uniform sampler2D wall;

vec2 wallUv(vec2 px) {                    // same crop as `swaybg -m fill`
    vec2 uv = px / screenSize;
    float sa = screenSize.x / screenSize.y;
    if (imgAspect > sa) uv.x = (uv.x - 0.5) * sa / imgAspect + 0.5;
    else                uv.y = (uv.y - 0.5) * imgAspect / sa + 0.5;
    return clamp(uv, 0.001, 0.999);
}
float box(vec2 p, vec2 h, float r) {
    vec2 q = abs(p) - h + r;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}
vec3 frosted(vec2 px) {
    vec3 c = vec3(0.0);
    float w = 0.0;
    for (int i = 0; i < 20; i++) {        // golden-angle disc
        float f = (float(i) + 0.5) / 20.0;
        float a = float(i) * 2.39996;
        float k = 1.0 - 0.6 * f;
        c += texture(wall, wallUv(px + vec2(cos(a), sin(a)) * sqrt(f) * frost)).rgb * k;
        w += k;
    }
    return c / w;
}
void main() {
    vec2 p = qt_TexCoord0 * itemSize - itemSize * 0.5;
    vec2 h = itemSize * 0.5 - pad;
    float r = min(radius, min(h.x, h.y));
    float d = box(p, h, r);

    float shadow = 0.34 * exp(-max(box(p - vec2(0.0, 5.0), h, r), 0.0) / (pad * 0.32));
    shadow *= smoothstep(pad, pad * 0.4, d);

    vec2 n = vec2(box(p + vec2(1, 0), h, r) - box(p - vec2(1, 0), h, r),
                  box(p + vec2(0, 1), h, r) - box(p - vec2(0, 1), h, r));
    n = length(n) > 0.001 ? normalize(n) : vec2(0.0);
    float rimW = min(22.0, min(h.x, h.y));
    float rim = pow(clamp(1.0 + d / rimW, 0.0, 1.0), 2.6);

    vec2 px = origin + qt_TexCoord0 * itemSize;
    vec2 off = -n * rim * bend;
    vec3 c = frosted(px + off);
    c.r = mix(c.r, texture(wall, wallUv(px + off * 1.25)).r, rim * 0.55);
    c.g = mix(c.g, texture(wall, wallUv(px + off * 1.10)).g, rim * 0.55);
    c.b = mix(c.b, texture(wall, wallUv(px + off * 0.95)).b, rim * 0.55);

    // 0.6 = overall darkness of the glass (1.0 is the original, darker look).
    // Bright backdrops get more tint, so light text stays readable on any wallpaper.
    float lum = dot(c, vec3(0.2126, 0.7152, 0.0722));
    c = mix(c * 1.18, tint.rgb, 0.6 * clamp(tint.a + 0.46 * smoothstep(0.12, 0.8, lum), 0.0, 0.88));

    float light = dot(n, normalize(vec2(-0.45, -0.9)));
    float line = smoothstep(-2.0, -0.6, d);
    c += line * (0.10 + 0.42 * pow(max(light, 0.0), 1.5) + 0.20 * pow(max(-light, 0.0), 3.0));
    c += 0.05 * smoothstep(0.0, -1.0, p.y / h.y);

    float a = 1.0 - smoothstep(-0.7, 0.7, d);
    fragColor = vec4(c * a, a + shadow * (1.0 - a)) * qt_Opacity;
}
