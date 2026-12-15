/**
 * Appearance recolouring, tested without a GLB or a GPU.
 *
 * The runtime side of the appearance work is a name lookup over a loaded scene
 * graph, so it can be tested against a scene graph built by hand. The one case
 * worth protecting is a material SHARED by two primitives: the brows are drawn
 * with the hair material, and an implementation that recoloured the first match
 * would leave them behind — a bug that is invisible until you look at the face.
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';

import { applyAppearance, collectMaterials, isDressed } from './appearance';

/** A stand-in for a dressed bake: five named materials, hair shared by two meshes. */
function dressedModel(): { root: THREE.Object3D; hair: THREE.MeshStandardMaterial } {
  const root = new THREE.Group();
  const hair = new THREE.MeshStandardMaterial({ name: 'hair', color: 0x000000 });
  const add = (name: string, mat?: THREE.Material) => {
    const m = new THREE.Mesh(
      new THREE.BufferGeometry(),
      mat ?? new THREE.MeshStandardMaterial({ name, color: 0x000000 }),
    );
    m.name = name;
    root.add(m);
  };
  add('skin');
  add('eye_sclera');
  add('eye_iris');
  add('hair', hair);
  add('brow', hair); // same material instance, as the bake emits
  add('shirt');
  return { root, hair };
}

test('every named material is found, and a shared one is listed once', () => {
  const { root } = dressedModel();
  const mats = collectMaterials(root);
  assert.deepEqual(
    [...mats.keys()].sort(),
    ['eye_iris', 'eye_sclera', 'hair', 'shirt', 'skin'],
    'brow shares the hair material, so it must not appear as its own name',
  );
  assert.equal(mats.get('hair')!.length, 1, 'the shared instance is collected once, not twice');
});

test('applying a colour changes exactly the slots asked for', () => {
  const { root } = dressedModel();
  const before = collectMaterials(root);
  const shirtBefore = (before.get('shirt')![0] as THREE.MeshStandardMaterial).color.getHex();

  const applied = applyAppearance(root, { skin: 0x8a5a3c, hair: 0x6b4426 });
  assert.deepEqual(applied.sort(), ['hair', 'skin']);

  const after = collectMaterials(root);
  assert.equal((after.get('skin')![0] as THREE.MeshStandardMaterial).color.getHex(), 0x8a5a3c);
  assert.equal((after.get('hair')![0] as THREE.MeshStandardMaterial).color.getHex(), 0x6b4426);
  assert.equal(
    (after.get('shirt')![0] as THREE.MeshStandardMaterial).color.getHex(), shirtBefore,
    'a slot that was not asked for must be left alone',
  );
});

test('recolouring hair also recolours the brows that share it', () => {
  const { root, hair } = dressedModel();
  applyAppearance(root, { hair: 0x9a9490 });
  const brow = root.children.find((c) => c.name === 'brow') as THREE.Mesh;
  assert.equal((brow.material as THREE.MeshStandardMaterial).color.getHex(), 0x9a9490);
  assert.equal(hair.color.getHex(), 0x9a9490, 'both meshes point at the one instance');
});

test('a plain bake is detected rather than silently ignored', () => {
  const plain = new THREE.Group();
  const m = new THREE.Mesh(
    new THREE.BufferGeometry(),
    new THREE.MeshStandardMaterial({ name: 'body', color: 0xd2d2dc }),
  );
  plain.add(m);

  assert.equal(isDressed(plain), false, 'the old single-material bake is not dressed');
  assert.deepEqual(applyAppearance(plain, { skin: 0x8a5a3c }), [],
    'nothing is applied, and nothing throws');
  assert.equal(isDressed(dressedModel().root), true);
});

test('unknown slots and materials without a colour are skipped safely', () => {
  const root = new THREE.Group();
  // A material with no colour channel at all — not emitted by the bake, but a
  // hand-edited GLB could carry one and it must not throw.
  const odd = new THREE.ShadowMaterial();
  odd.name = 'skin';
  root.add(new THREE.Mesh(new THREE.BufferGeometry(), odd));
  assert.doesNotThrow(() => applyAppearance(root, { skin: 0x112233 }));
});
