// The scene owns the animation and scissor rectangles. This pass only samples
// the project's pixel landscape. Edges, highlights and text stay in CSS.
type Pair = [number, number]
type Lens = {
  size: Pair
  center: Pair
  halfSize: Pair
  radius: number
  layered?: boolean
  viewScale: Pair
  viewOffset: Pair
}

const vertex = `#version 300 es
out vec2 uv;
void main() {
  uv = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
  gl_Position = vec4(uv * vec2(2., -2.) + vec2(-1., 1.), 0., 1.);
}`

const fragment = `#version 300 es
precision highp float;
in vec2 uv;
out vec4 color;
uniform sampler2D landscape;
uniform vec4 crop;
uniform vec4 box;
uniform vec2 viewport;
uniform float corner;

void main() {
  vec2 point = uv;
  float coverage = 1.;
  if (corner >= 0.) {
    // Range and outward normal of the rounded rectangle in CSS pixels.
    vec2 p = uv * viewport - box.xy;
    vec2 q = abs(p) - box.zw + corner;
    vec2 nearest = max(q, vec2(0.));
    float d = length(nearest) + min(0., max(q.x, q.y)) - corner;
    float aa = max(fwidth(d), 0.5);
    coverage = 1. - smoothstep(-aa, aa, d);
    vec2 n = length(nearest) > 0.0001 ? normalize(nearest)
             : (q.x > q.y ? vec2(1.,0.) : vec2(0.,1.));
    float band = clamp(min(box.z, box.w) * .38, 6., 17.);
    float facing = smoothstep(-band, 0., d);
    point -= sign(p) * n * (band * .49 * facing * facing) / viewport;
  }
  vec2 coord = (point - .5) * crop.xy + .5 + crop.zw;
  color = texture(landscape, coord) * coverage;
}`

export class LiquidGlass {
  readonly gl: WebGL2RenderingContext
  private readonly program: WebGLProgram
  private readonly plate: WebGLTexture
  private readonly crop: WebGLUniformLocation | null
  private readonly box: WebGLUniformLocation | null
  private readonly viewport: WebGLUniformLocation | null
  private readonly corner: WebGLUniformLocation | null

  constructor(canvas: HTMLCanvasElement) {
    const gl = canvas.getContext("webgl2", { alpha: false, antialias: false, depth: false })
    if (!gl) throw new Error("WebGL 2 unavailable")
    this.gl = gl
    const program = gl.createProgram()
    if (!program) throw new Error("Cannot allocate glass program")
    this.program = program
    try {
      for (const [type, code] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]] as const) {
        const stage = gl.createShader(type)
        if (!stage) throw new Error("Cannot allocate glass shader")
        gl.shaderSource(stage, code)
        gl.compileShader(stage)
        gl.attachShader(program, stage)
        gl.deleteShader(stage)
      }
      gl.linkProgram(program)
      if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
        throw new Error(gl.getProgramInfoLog(program) || "Glass shader link failed")
      }
      const texture = gl.createTexture()
      if (!texture) throw new Error("Cannot allocate landscape")
      this.plate = texture
    } catch (error) {
      gl.deleteProgram(program)
      throw error
    }
    gl.useProgram(program)
    this.crop = gl.getUniformLocation(program, "crop")
    this.box = gl.getUniformLocation(program, "box")
    this.viewport = gl.getUniformLocation(program, "viewport")
    this.corner = gl.getUniformLocation(program, "corner")
    gl.bindTexture(gl.TEXTURE_2D, this.plate)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE)
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)
  }

  source(frame: TexImageSource) {
    const gl = this.gl
    gl.bindTexture(gl.TEXTURE_2D, this.plate)
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, frame)
  }

  draw({size, center, halfSize, radius, layered, viewScale, viewOffset}: Lens) {
    const gl = this.gl
    if (!layered) {
      gl.viewport(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight)
      gl.uniform2f(this.viewport, size[0], size[1])
      gl.uniform4f(this.crop, viewScale[0], viewScale[1], viewOffset[0], viewOffset[1])
    }
    gl.uniform4f(this.box, center[0], center[1], halfSize[0], halfSize[1])
    gl.uniform1f(this.corner, layered ? Math.min(radius, ...halfSize) : -1)
    gl.drawArrays(gl.TRIANGLES, 0, 3)
  }

  dispose() {
    this.gl.deleteTexture(this.plate)
    this.gl.deleteProgram(this.program)
  }
}
