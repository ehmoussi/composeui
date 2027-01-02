/* the parts of three.js that `scenes.js` names: `make web-deps` bundles them, and what they use,
   in `three.min.js`, as the global `THREE`. Add a name here before `scenes.js` uses it */
export {
  BufferAttribute, BufferGeometry, Color, ColorManagement, DataTexture, DoubleSide,
  InstancedBufferGeometry, LinearSRGBColorSpace, LineSegments, Mesh, NotEqualStencilFunc,
  PerspectiveCamera, Points, ReplaceStencilOp, RGBAFormat, Scene, ShaderMaterial, Vector2, Vector3,
  WebGLRenderer
} from "./vendor/three/three.module.js";
