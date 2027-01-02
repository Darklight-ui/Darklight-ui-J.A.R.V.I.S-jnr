import { useEffect, useRef } from "react";
import * as THREE from "three";
import type { AssistantStatus } from "../types";

type Props = {
  status: AssistantStatus;
};

export default function VoiceOrb({ status }: Props) {
  const mountRef = useRef<HTMLDivElement>(null);
  const statusRef = useRef(status);

  statusRef.current = status;

  useEffect(() => {
    const mount = mountRef.current;
    if (!mount) return;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 100);
    camera.position.z = 5.2;

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setClearColor(0x000000, 0);
    mount.appendChild(renderer.domElement);

    const geometry = new THREE.SphereGeometry(1.42, 104, 80);
    const position = geometry.attributes.position;
    const original = new Float32Array(position.array);
    const colors = new Float32Array(position.count * 3);
    const cyan = new THREE.Color("#08cfff");
    const blue = new THREE.Color("#4c66ff");
    const magenta = new THREE.Color("#ff35e8");
    const color = new THREE.Color();
    for (let i = 0; i < position.count; i++) {
      const x = original[i * 3] / 1.42;
      const y = original[i * 3 + 1] / 1.42;
      const mix = THREE.MathUtils.clamp((x + 0.88) / 1.76, 0, 1);
      if (mix < 0.52) color.copy(cyan).lerp(blue, mix / 0.52);
      else color.copy(blue).lerp(magenta, (mix - 0.52) / 0.48);
      const upperGlow = THREE.MathUtils.smoothstep(y, -0.45, 0.9) * 0.2;
      colors[i * 3] = color.r * (1 + upperGlow);
      colors[i * 3 + 1] = color.g * (1 + upperGlow);
      colors[i * 3 + 2] = color.b * (1 + upperGlow);
    }
    geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));

    const wireframe = new THREE.Mesh(
      geometry,
      new THREE.MeshBasicMaterial({
        color: 0xffffff,
        vertexColors: true,
        wireframe: true,
        transparent: true,
        opacity: 0.82,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
    );
    scene.add(wireframe);

    const innerGeometry = geometry.clone();
    const innerPosition = innerGeometry.attributes.position;
    const innerOriginal = new Float32Array(innerPosition.array);
    const inner = new THREE.Mesh(
      innerGeometry,
      new THREE.MeshBasicMaterial({
        color: 0xb566ff,
        wireframe: true,
        transparent: true,
        opacity: 0.2,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
    );
    inner.scale.setScalar(0.975);
    inner.rotation.set(0.28, 0.42, 0.18);
    scene.add(inner);

    const particleGeometry = new THREE.BufferGeometry();
    const particleCount = 640;
    const particlePositions = new Float32Array(particleCount * 3);
    const particleColors = new Float32Array(particleCount * 3);
    for (let i = 0; i < particlePositions.length; i += 3) {
      const radius = 1.58 + Math.random() * 0.56;
      const theta = Math.random() * Math.PI * 2;
      const phi = Math.acos(2 * Math.random() - 1);
      particlePositions[i] = radius * Math.sin(phi) * Math.cos(theta);
      particlePositions[i + 1] = radius * Math.sin(phi) * Math.sin(theta);
      particlePositions[i + 2] = radius * Math.cos(phi);
      const particleMix = (particlePositions[i] / radius + 1) * 0.5;
      const particleColor = cyan.clone().lerp(magenta, particleMix);
      particleColors[i] = particleColor.r;
      particleColors[i + 1] = particleColor.g;
      particleColors[i + 2] = particleColor.b;
    }
    particleGeometry.setAttribute("position", new THREE.BufferAttribute(particlePositions, 3));
    particleGeometry.setAttribute("color", new THREE.BufferAttribute(particleColors, 3));
    const particles = new THREE.Points(
      particleGeometry,
      new THREE.PointsMaterial({
        color: 0xffffff,
        vertexColors: true,
        size: 0.024,
        transparent: true,
        opacity: 0.9,
        sizeAttenuation: true,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
    );
    scene.add(particles);

    const resize = () => {
      const width = mount.clientWidth;
      const height = mount.clientHeight;
      if (!width || !height) return;
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
    };
    resize();
    const resizeObserver = new ResizeObserver(resize);
    resizeObserver.observe(mount);

    let frame = 0;
    let previous = performance.now();
    const animate = (now: number) => {
      frame = requestAnimationFrame(animate);
      const elapsed = (now - previous) / 1000;
      previous = now;

      const currentStatus = statusRef.current;
      const intensity = currentStatus === "speaking" ? 0.085
        : currentStatus === "listening" ? 0.052
        : currentStatus === "thinking" ? 0.04
        : 0.022;
      const time = now * (currentStatus === "thinking" ? 0.00072 : 0.00048);
      for (let i = 0; i < position.count; i++) {
        const x = original[i * 3] / 1.42;
        const y = original[i * 3 + 1] / 1.42;
        const z = original[i * 3 + 2] / 1.42;
        const wave =
          Math.sin(x * 5.2 + time * 1.4) * Math.sin(y * 4.1 - time) +
          Math.sin(z * 6.4 - time * 0.8 + x * 2.2) * 0.52 +
          Math.cos(y * 7.1 + z * 2.8 + time * 0.65) * 0.28;
        const scale = 1 + wave * intensity;
        position.setXYZ(i, original[i * 3] * scale, original[i * 3 + 1] * scale, original[i * 3 + 2] * scale);
        innerPosition.setXYZ(
          i,
          innerOriginal[i * 3] * (1 + wave * intensity * 0.76),
          innerOriginal[i * 3 + 1] * (1 + wave * intensity * 0.76),
          innerOriginal[i * 3 + 2] * (1 + wave * intensity * 0.76)
        );
      }
      position.needsUpdate = true;
      innerPosition.needsUpdate = true;

      const rotationSpeed = currentStatus === "thinking" ? -0.11 : currentStatus === "listening" ? 0.1 : 0.055;
      wireframe.rotation.y += elapsed * rotationSpeed;
      wireframe.rotation.x += elapsed * (currentStatus === "speaking" ? 0.075 : 0.026);
      inner.rotation.y -= elapsed * (currentStatus === "speaking" ? 0.17 : 0.065);
      inner.rotation.x += elapsed * 0.025;
      particles.rotation.y += elapsed * (currentStatus === "listening" ? 0.08 : 0.035);

      const breathe = currentStatus === "speaking" ? 0.022 : currentStatus === "listening" ? 0.012 : 0.006;
      const pulse = 1 + Math.sin(now * (currentStatus === "thinking" ? 0.0012 : 0.0018)) * breathe;
      wireframe.scale.setScalar(pulse);
      inner.scale.setScalar(pulse * 0.975);

      renderer.render(scene, camera);
    };
    frame = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(frame);
      resizeObserver.disconnect();
      geometry.dispose();
      innerGeometry.dispose();
      particleGeometry.dispose();
      (wireframe.material as THREE.Material).dispose();
      (inner.material as THREE.Material).dispose();
      (particles.material as THREE.Material).dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);

  return (
    <div className={`orb orb--${status}`} aria-hidden="true">
      <div className="orb__halo" />
      <div ref={mountRef} className="orb__canvas" />
    </div>
  );
}
