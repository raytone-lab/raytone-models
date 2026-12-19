#version 440
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform Parameters {
    mat4 qt_Matrix;
    float qt_Opacity;
    float phase;
    float corner;
    vec2 dimensions;
    vec4 sceneTint;
};

float lobe(vec2 point, vec2 center, vec2 extent, float angle) {
    float cosine = cos(angle), sine = sin(angle);
    vec2 delta = mat2(cosine, -sine, sine, cosine) * (point - center) / extent;
    return exp(-dot(delta, delta));
}

vec3 fluid(vec2 point) {
    float wave = sin(phase), ripple = sin(phase * 2.0);
    point.x += .025 * sin(point.y * 7.0 + phase * 2.0);
    float fold = lobe(point, vec2(.52 + .15 * wave - .07 * ripple, .76), vec2(.235, .46), -.12 - .52 * wave);
    float crest = lobe(point, vec2(.77 - .55 * wave, .20 - .10 * ripple), vec2(.235, .23), -.50 + .45 * wave);
    float base = (point.y - 1.045 + .17 * point.x - .075 * sin(point.x * 5.0 + phase * 2.0)) / .092;
    float hollow = lobe(point, vec2(.85 - .55 * wave, .59 - .13 * wave), vec2(.19 + .025 * cos(phase), .32), .1 + .5 * wave);
    float density = (fold + .56 * crest + .90 * exp(-base * base)) * (1.0 - .78 * hollow);
    vec3 color = mix(vec3(.045,.09,.20), vec3(.09,.24,.49), smoothstep(.015,.20,density));
    color = mix(color, vec3(.22,.56,.93), smoothstep(.16,.49,density));
    color = mix(color, vec3(.045,.205,.52), smoothstep(.40,.73,density));
    return mix(color, vec3(.012,.034,.105), smoothstep(.62,.93,density));
}

void main() {
    vec2 uv = qt_TexCoord0;
    vec2 pixel = uv * dimensions;
    float rib = fract(uv.x * clamp(floor(dimensions.x / 13.0), 32.0, 110.0)) - .5;
    vec2 lens = uv + vec2(rib * .024, (rib * rib - .0833) * .042);
    vec3 color = .40 * fluid(lens);
    color += .24 * (fluid(lens + vec2(0,.025)) + fluid(lens - vec2(0,.025)));
    color += .06 * (fluid(lens + vec2(0,.055)) + fluid(lens - vec2(0,.055)));
    float edge = pow(abs(rib) * 2.0, 10.0);
    color += vec3(.036,.065,.095) * (rib * .85 + edge * .43);
    color = mix(vec3(.022,.033,.064), color, .09 + .88 * smoothstep(.08,.61,uv.x));
    color = mix(color, sceneTint.rgb * color.b / .93, smoothstep(.0, .55, uv.x));
    color *= 1.0 - .38 * smoothstep(.63,1.0,uv.y);
    vec2 bounds = abs(pixel - dimensions * .5) - dimensions * .5 + corner;
    float mask = 1.0 - smoothstep(corner - .6, corner + .4, length(max(bounds, vec2(0))));
    fragColor = vec4(color, 1.0) * (mask * qt_Opacity);
}
