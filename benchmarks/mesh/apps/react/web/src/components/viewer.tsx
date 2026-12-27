import { OrbitControls, PerspectiveCamera } from "@react-three/drei"
import { Canvas, type RootState, useThree } from "@react-three/fiber"
import { useEffect, useImperativeHandle, useRef } from "react"
import { MathUtils, Vector3 } from "three"

import { Legend } from "@/components/legend"
import { Pipe, type Place } from "@/components/pipe"
import type { Frame } from "@/lib/api"
import { LENGTH, OUTER_RADIUS, type Range } from "@/lib/pipe"

type Controls = React.ComponentRef<typeof OrbitControls>

const BACKGROUND = "#f3f4f6"
const CENTER = new Vector3(0, 0, LENGTH / 2)
/** The radius of the sphere around the pipe. */
const RADIUS = Math.hypot(LENGTH / 2, OUTER_RADIUS)
const FIELD_OF_VIEW = 30
/** From the center of the pipe to the camera: the end z = 400, the bore, and the length show. */
const FIRST_DIRECTION = new Vector3(1.1, 0.6, 1).normalize()
const FRONT_DIRECTION = new Vector3(0, 0, 1)

export interface ViewerHandle {
  showFront: () => void
  /** Draw the view and its legend in a PNG file. */
  toFile: () => Promise<Blob>
}

export function Viewer({
  frame,
  range,
  deformation,
  hasEdges,
  hasOutline,
  onPoint,
  ref,
}: {
  frame: Frame | undefined
  range: Range | undefined
  deformation: number
  hasEdges: boolean
  hasOutline: boolean
  onPoint: (place: Place | null) => void
  ref: React.Ref<ViewerHandle>
}) {
  const legend = useRef<SVGSVGElement>(null)
  return (
    <section
      aria-label="Pipe"
      className="relative min-h-0 flex-1 overflow-hidden"
      style={{ background: BACKGROUND }}
    >
      {/* flat: without the tone mapping, which would change the colors of the scale.
          Without antialiasing: it halves the images per second without a graphics card. */}
      <Canvas
        flat
        frameloop="demand"
        dpr={[1, 2]}
        gl={{ antialias: false }}
        raycaster={{ firstHitOnly: true }}
      >
        <color attach="background" args={[BACKGROUND]} />
        <ambientLight intensity={1.4} />
        <Camera ref={ref} legend={legend} />
        {frame && range && (
          <Pipe
            frame={frame}
            range={range}
            deformation={deformation}
            hasEdges={hasEdges}
            hasOutline={hasOutline}
            onPoint={onPoint}
          />
        )}
      </Canvas>
      {frame && range && (
        <Legend ref={legend} field={frame.view.field} range={range} />
      )}
    </section>
  )
}

/** Look at the whole pipe, also after the user moved it aside. */
function lookFrom(
  { camera, size, invalidate }: RootState,
  controls: Controls | null,
  direction: Vector3
) {
  const half = MathUtils.degToRad(FIELD_OF_VIEW / 2)
  const narrowest = Math.atan(
    Math.tan(half) * Math.min(1, size.width / size.height)
  )
  const distance = RADIUS / Math.sin(narrowest)
  camera.position.copy(CENTER).addScaledVector(direction, distance)
  controls?.target.copy(CENTER) // the controls turn the camera toward it
  invalidate()
}

/** The camera, with its light, the mouse, and what the buttons of the page do with it. */
function Camera({
  ref,
  legend,
}: {
  ref: React.Ref<ViewerHandle>
  legend: React.RefObject<SVGSVGElement | null>
}) {
  const get = useThree((state) => state.get)
  const controls = useRef<Controls>(null)

  useEffect(() => lookFrom(get(), controls.current, FIRST_DIRECTION), [get])

  useImperativeHandle(ref, () => ({
    showFront: () => lookFrom(get(), controls.current, FRONT_DIRECTION),
    toFile: async () => {
      const { gl, scene, camera, size } = get()
      const image = document.createElement("canvas")
      image.width = gl.domElement.width
      image.height = gl.domElement.height
      const context = image.getContext("2d")!
      // drawn again, and read at once: the browser clears the image once it is on the screen
      gl.render(scene, camera)
      context.drawImage(gl.domElement, 0, 0)
      if (legend.current) {
        const drawing = new Image()
        const source = new XMLSerializer().serializeToString(legend.current)
        drawing.src = `data:image/svg+xml,${encodeURIComponent(source)}`
        await drawing.decode()
        const scale = image.width / size.width
        const { width, height } = drawing
        const left = image.width - (width + 16) * scale
        context.drawImage(
          drawing,
          left,
          16 * scale,
          width * scale,
          height * scale
        )
      }
      return new Promise((resolve, reject) =>
        image.toBlob((blob) =>
          blob ? resolve(blob) : reject(new Error("no image"))
        )
      )
    },
  }))

  return (
    <>
      <PerspectiveCamera makeDefault fov={FIELD_OF_VIEW} near={10} far={5000}>
        <pointLight decay={0} intensity={2.4} />
      </PerspectiveCamera>
      <OrbitControls
        ref={controls}
        target={CENTER}
        enableDamping={false}
        minDistance={100}
        maxDistance={3000}
      />
    </>
  )
}
