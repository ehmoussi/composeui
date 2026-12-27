import { useQuery } from "@tanstack/react-query"
import { type ThreeEvent, useThree } from "@react-three/fiber"
import { useEffect, useLayoutEffect, useMemo, useState } from "react"
import { BufferAttribute, BufferGeometry, type Mesh } from "three"
import { acceleratedRaycast, MeshBVH } from "three-mesh-bvh"

import { edgesOptions, type Frame, type Surface } from "@/lib/api"
import { createColorTexture } from "@/lib/colors"
import type { Range } from "@/lib/pipe"

/** A place on the pipe: a triangle of a surface, and the shares of its corners. */
export interface Place {
  surface: Surface
  points: readonly [number, number, number]
  shares: readonly [number, number, number]
}

function movePoints(
  geometry: BufferGeometry,
  surface: Surface,
  displacements: Frame["displacements"],
  deformation: number
) {
  const points = geometry.getAttribute("position") as BufferAttribute
  points.copyArray(surface.points)
  if (displacements) {
    for (let index = 0; index < displacements.length; index++) {
      points.array[index] += deformation * displacements[index]
    }
  }
  points.needsUpdate = true
  geometry.boundsTree = undefined
}

/** Find what is under the pointer in a tree of the triangles, made when it is first needed. */
function raycast(this: Mesh, ...search: Parameters<Mesh["raycast"]>) {
  this.geometry.boundsTree ??= new MeshBVH(this.geometry, { indirect: true })
  acceleratedRaycast.apply(this, search)
}

/** The pipe of a frame. A new step writes in the buffers of the geometry, which stays. */
export function Pipe({
  frame,
  range,
  deformation,
  hasEdges,
  hasOutline,
  onPoint,
}: {
  frame: Frame
  range: Range
  deformation: number
  hasEdges: boolean
  hasOutline: boolean
  onPoint: (place: Place | null) => void
}) {
  const { surface, values, displacements } = frame
  const invalidate = useThree((state) => state.invalidate)
  const [colors] = useState(createColorTexture)

  const geometry = useMemo(() => {
    const geometry = new BufferGeometry()
    const points = new BufferAttribute(surface.points.slice(), 3)
    geometry.setAttribute("position", points)
    // the texture of the scale finds the color of a value from its `repeat` and its `offset`
    const places = new Float32Array(surface.points.length / 3)
    geometry.setAttribute("uv", new BufferAttribute(places, 1))
    geometry.setIndex(new BufferAttribute(surface.triangles, 1))
    return geometry
  }, [surface])
  useEffect(() => () => geometry.dispose(), [geometry])

  useLayoutEffect(() => {
    const places = geometry.getAttribute("uv") as BufferAttribute
    places.copyArray(values)
    places.needsUpdate = true
    invalidate()
  }, [geometry, values, invalidate])

  useLayoutEffect(() => {
    movePoints(geometry, surface, displacements, deformation)
    invalidate()
  }, [geometry, surface, displacements, deformation, invalidate])

  function point({ face, barycoord }: ThreeEvent<PointerEvent>) {
    if (!face || !barycoord) return
    onPoint({
      surface,
      points: [face.a, face.b, face.c],
      shares: [barycoord.x, barycoord.y, barycoord.z],
    })
  }

  const [low, high] = range
  const span = Math.max(high - low, 1e-6)
  return (
    <>
      <mesh
        geometry={geometry}
        raycast={raycast}
        frustumCulled={false}
        onPointerMove={point}
        onPointerOut={() => onPoint(null)}
      >
        {/* flat: the shading then follows the deformation without normals to compute */}
        <meshLambertMaterial
          flatShading
          polygonOffset
          polygonOffsetFactor={1}
          polygonOffsetUnits={1}
        >
          <primitive
            attach="map"
            object={colors}
            repeat-x={1 / span}
            offset-x={-low / span}
          />
        </meshLambertMaterial>
      </mesh>
      <Edges surface={surface} geometry={geometry} isVisible={hasEdges} />
      {hasOutline && (
        <lineSegments frustumCulled={false}>
          <bufferGeometry key={JSON.stringify(surface.selection)}>
            <bufferAttribute
              attach="attributes-position"
              args={[surface.outline, 3]}
            />
          </bufferGeometry>
          <lineBasicMaterial color="#6d28d9" />
        </lineSegments>
      )}
    </>
  )
}

/** The edges of the hexahedra, which move with the points of the pipe: they share them. */
function Edges({
  surface,
  geometry,
  isVisible,
}: {
  surface: Surface
  geometry: BufferGeometry
  isVisible: boolean
}) {
  const { data: ends } = useQuery({
    ...edgesOptions(surface.selection),
    enabled: isVisible,
  })
  const lines = useMemo(() => {
    if (!ends) return null
    const lines = new BufferGeometry()
    lines.setAttribute("position", geometry.getAttribute("position"))
    lines.setIndex(new BufferAttribute(ends, 1))
    return lines
  }, [geometry, ends])
  useEffect(() => () => lines?.dispose(), [lines])

  if (!lines) return null
  // hidden rather than removed: to dispose of the lines would free the points of the pipe
  return (
    <lineSegments geometry={lines} visible={isVisible} frustumCulled={false}>
      <lineBasicMaterial color="#1f2937" />
    </lineSegments>
  )
}
