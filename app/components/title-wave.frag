#version 440
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform Parameters {
    mat4 qt_Matrix;
    float qt_Opacity;
    float phase;
};
layout(binding = 1) uniform sampler2D source;

void main() {
    float center = mix(-0.28, 1.28, phase);
    float shine = 1.0 - smoothstep(0.0, 0.28, abs(qt_TexCoord0.x - center));
    vec4 glyph = texture(source, qt_TexCoord0);
    glyph.rgb *= mix(0.40, 1.0, shine);
    fragColor = glyph * qt_Opacity;
}
