// Section ripple for Crownwatch's software controls.
// Visual direction: James Camarota's Waves at Home.
Texture2D oldSection : register(t0);
Texture2D newSection : register(t1);
SamplerState clampLinear : register(s0);

cbuffer Transition : register(b0) {
    float2 extent;
    float2 source;
    float3 accent;
    float enabled;
    float elapsed;
    float reach;
    float width;
    float overlay;
};

float4 WaveVS(uint vertex : SV_VertexID) : SV_Position {
    float2 corner = float2((vertex << 1) & 2, vertex & 2);
    return float4(corner * float2(2, -2) + float2(-1, 1), 0, 1);
}

float3 sampleSection(Texture2D section, float2 pixelPosition) {
    return section.SampleLevel(clampLinear, pixelPosition / extent, 0).rgb;
}

float3 refractSection(Texture2D section, float2 pixelPosition, float2 direction,
                     float blur, float separation) {
    float2 cross = float2(-direction.y, direction.x);
    float3 middle = sampleSection(section, pixelPosition);
    float3 radialR = sampleSection(section, pixelPosition + direction * (blur + separation));
    float3 radialL = sampleSection(section, pixelPosition - direction * (blur + separation));
    float3 axial = sampleSection(section, pixelPosition + cross * blur) +
                   sampleSection(section, pixelPosition - cross * blur);
    middle = 0.44 * middle + 0.16 * axial + 0.12 * (radialR + radialL);
    return lerp(middle, float3(radialR.r, middle.g, radialL.b),
                saturate(separation * 0.20));
}

float scatter(float2 cell) {
    return frac(dot(frac(cell * float2(0.12731, 0.21617)), float2(17.391, 20.277)));
}

float4 WavePS(float4 screen : SV_Position) : SV_Target {
    float2 pixelPosition = screen.xy;
    if (overlay > 0.5 && (elapsed <= 0.001 || elapsed >= 1.35)) return 0;
    if (elapsed <= 0.001) return float4(sampleSection(oldSection, pixelPosition), 1);
    if (elapsed >= 1.35) return float4(sampleSection(newSection, pixelPosition), 1);

    // Inverse of the outgoing radius makes every pixelPosition settle on its own clock.
    const float anticipation = 0.095;
    const float crossing = 0.58;
    float phase = saturate((elapsed - anticipation) / crossing);
    float radius = reach * phase * (2.0 - phase);
    float2 span = pixelPosition - source;
    float distance = length(span);
    float2 direction = span / max(distance, 0.75);
    float edge = (distance - radius) / width;
    float veil = 1.0 - smoothstep(-0.34, 0.16, edge);
    veil *= smoothstep(0.055, 0.14, elapsed);
    float lean = smoothstep(0.0, 0.075, elapsed) * (1.0 - smoothstep(0.095, 0.24, elapsed));
    float arrive = anticipation + crossing * (1.0 - sqrt(1.0 - saturate(distance / reach)));
    float settling = smoothstep(0.0, 0.59, elapsed - arrive);
    float wake = (1.0 - settling) * (1.0 - settling);
    float halo = exp(-1.7 * edge * edge);
    float activate = smoothstep(0.083, 0.17, elapsed);
    float dissolve = 1.0 - smoothstep(0.96, 1.35, elapsed);

    float angle = distance > 0.001 ? atan2(span.y, span.x) : 0.0;
    float shimmer = 0.5 + 0.5 * cos(2.0 * angle - 2.3 * elapsed + 0.5 * sin(3.0 * angle));
    float3 warm = float3(1.0, 0.71, 0.41);
    float3 cool = float3(0.44, 0.71, 1.0);
    float3 spectrum = lerp(lerp(cool, warm, enabled), accent, shimmer * 0.82);
    float rim = exp(-24.0 * edge * edge);
    float inner = 3.4 * (edge + 0.21);
    float glint = exp(-inner * inner);
    float3 reflection = spectrum * (halo * 0.48 + glint * 0.14) +
                        float3(1.0, 0.95, 0.81) * (rim * 0.52);
    float2 margin = min(pixelPosition, extent - pixelPosition);
    float polar = sin(dot(pixelPosition, float2(0.013, 0.016)) + 2.2 * elapsed);
    float reflectedEdge = exp(-min(margin.x, margin.y) / 12.0) * veil * dissolve *
        (0.13 + 0.17 * polar * polar) * smoothstep(0.15, 0.48, elapsed);
    float3 light = saturate(activate * dissolve * reflection + spectrum * reflectedEdge);
    if (overlay > 0.5) {
        float lens = 0.44 * halo * activate * dissolve;
        float local = lean * 0.19 * exp(-distance / max(1.0, width * 2.6));
        float opacity = saturate(lens + local + reflectedEdge * 0.65);
        if (opacity < 0.004) return 0;
        float3 glass = refractSection(newSection, pixelPosition - direction * (lens * 14.0 + local * 23.0),
                                     direction, lens * 7.0, lens * 4.1);
        return float4(saturate(glass + light * 1.65) * opacity + light * 0.32, opacity);
    }

    float3 oldImage = sampleSection(oldSection, pixelPosition);
    if (lean + halo * activate > 0.008) {
        float bent = lean * 7.5 * exp(-distance / (reach * 0.42)) + halo * activate * 10.5;
        oldImage = refractSection(oldSection, pixelPosition - direction * bent, direction,
            lean * 1.7 + 5.1 * halo * activate, lean * 1.0 + 2.0 * halo * activate);
    }
    float3 newImage = sampleSection(newSection, pixelPosition);
    if (veil * wake > 0.008) {
        newImage = refractSection(newSection, pixelPosition + direction * (wake * 8.0), direction,
                                 wake * 7.0, wake * 2.5);
        // The blurred portion darkens near the new edge, so the highlight reads
        // on both the dark and pale palettes.
        float3 shadow = lerp(float3(0.030, 0.047, 0.080), accent * 0.23, 0.30);
        newImage = lerp(newImage, shadow, wake * (0.39 - 0.08 * enabled));
    }

    float3 color = lerp(oldImage, newImage, veil);
    color = 1.0 - (1.0 - color * (1.0 - halo * activate * 0.19 * dissolve)) * (1.0 - light);

    float2 cell = floor(pixelPosition / 13.0);
    float seed = scatter(cell);
    if (seed > 0.87 && veil * wake > 0.02) {
        float2 grain = frac(pixelPosition / 13.0) - float2(scatter(cell.yx + 7.0), scatter(cell + 4.0));
        float dotLight = 1.0 - smoothstep(0.023, 0.095, length(grain));
        color += spectrum * dotLight * veil * wake * (0.32 + 0.12 * sin(elapsed * 18.0 + seed * 91.0));
    }
    return float4(saturate(color), 1);
}
