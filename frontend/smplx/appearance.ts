/**
 * Recolour the baked SMPL-X character at runtime.
 *
 * The bake splits the body into named materials (offline/smplx/appearance.py):
 * `skin`, `eye_sclera`, `eye_iris`, `hair`, `shirt`. This finds them by NAME on
 * a loaded GLB and sets their base colour, which is the one appearance change
 * that is honest to make at runtime — geometry is fixed at bake time, so this
 * cannot restyle the hair or refit the shirt, only repaint what is there.
 *
 * Names are the contract with the Python side. Renaming a material there breaks
 * the lookup here, which is why the bake emits them in a fixed, sorted order and
 * says so.
 */
import * as THREE from 'three';

/** Material names the bake emits. Anything else on the model is left alone. */
export const APPEARANCE_SLOTS = ['skin', 'hair', 'shirt', 'eye_iris', 'eye_sclera'] as const;

export type AppearanceSlot = (typeof APPEARANCE_SLOTS)[number];

/** Hex colour per slot. Omitted slots keep whatever the bake gave them. */
export type AppearanceConfig = Partial<Record<AppearanceSlot, number>>;

/**
 * Presets offered in the UI. Skin tones are spaced across the range the ISL
 * corpus's signers span rather than being a generic swatch set; the point of the
 * control is that the avatar can look like the person who gave the data.
 */
export const SKIN_TONES: ReadonlyArray<{ name: string; hex: number }> = [
  { name: 'Deep', hex: 0x5a3a28 },
  { name: 'Warm', hex: 0x8a5a3c },
  { name: 'Medium', hex: 0xc2916f },
  { name: 'Light', hex: 0xe0b89a },
];

export const HAIR_COLOURS: ReadonlyArray<{ name: string; hex: number }> = [
  { name: 'Black', hex: 0x121010 },
  { name: 'Dark brown', hex: 0x3b2418 },
  { name: 'Brown', hex: 0x6b4426 },
  { name: 'Grey', hex: 0x9a9490 },
];

export const SHIRT_COLOURS: ReadonlyArray<{ name: string; hex: number }> = [
  { name: 'Blue', hex: 0x3a5a86 },
  { name: 'Charcoal', hex: 0x33363c },
  { name: 'Green', hex: 0x3d6b4a },
  { name: 'Maroon', hex: 0x6d2f3a },
  { name: 'Cream', hex: 0xd8cdb8 },
];

/**
 * Every material on `root`, indexed by name.
 *
 * A material may be shared by more than one primitive — brows are drawn with the
 * hair material — so each name maps to a LIST and all of them are recoloured
 * together. Returning the first would silently leave the brows behind.
 */
export function collectMaterials(root: THREE.Object3D): Map<string, THREE.Material[]> {
  const found = new Map<string, THREE.Material[]>();
  root.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    for (const m of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) {
      if (!m?.name) continue;
      const list = found.get(m.name);
      if (list) {
        if (!list.includes(m)) list.push(m);
      } else {
        found.set(m.name, [m]);
      }
    }
  });
  return found;
}

/**
 * Apply `config` to the materials of `root`.
 *
 * Returns the slots actually found, so a caller can tell a plain (undressed)
 * bake from a dressed one instead of assuming the model supports the controls.
 */
export function applyAppearance(root: THREE.Object3D, config: AppearanceConfig): AppearanceSlot[] {
  const mats = collectMaterials(root);
  const applied: AppearanceSlot[] = [];
  for (const slot of APPEARANCE_SLOTS) {
    const hex = config[slot];
    const list = mats.get(slot);
    if (hex === undefined || !list) continue;
    for (const m of list) {
      // Only PBR materials carry a colour; the bake emits nothing else, but a
      // hand-edited GLB might, and silently skipping beats throwing.
      const pbr = m as THREE.MeshStandardMaterial;
      if (pbr.color) pbr.color.setHex(hex);
    }
    applied.push(slot);
  }
  return applied;
}

/** True when the loaded model carries the dressed material set. */
export function isDressed(root: THREE.Object3D): boolean {
  const mats = collectMaterials(root);
  return mats.has('skin') && mats.has('hair');
}
