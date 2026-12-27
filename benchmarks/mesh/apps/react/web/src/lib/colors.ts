import {
  CanvasTexture,
  LinearFilter,
  SRGBColorSpace,
  type Texture,
} from "three"

/** The colors of the scale, from the lowest value to the highest, at equal distances. */
export const COLORS = [
  "#30409e",
  "#3b7fd4",
  "#35b8c8",
  "#5fcf7f",
  "#c3d943",
  "#f9b233",
  "#ee6a24",
  "#b3151d",
]

/** Paint the scale from left to right, as the gradient of the legend does. */
export function createColorTexture(): Texture {
  const canvas = document.createElement("canvas")
  canvas.width = 256
  canvas.height = 1
  const context = canvas.getContext("2d")!
  const gradient = context.createLinearGradient(0, 0, canvas.width, 0)
  COLORS.forEach((color, index) =>
    gradient.addColorStop(index / (COLORS.length - 1), color)
  )
  context.fillStyle = gradient
  context.fillRect(0, 0, canvas.width, canvas.height)
  const texture = new CanvasTexture(canvas)
  texture.colorSpace = SRGBColorSpace
  texture.generateMipmaps = false
  texture.minFilter = LinearFilter
  return texture
}
