/**
 * Signs built in the Sign Training Studio, made playable on this page now.
 *
 * Asks the Studio server which signs are usable (complete details, consent, and
 * a canonical plus avatar bake built from the current clips) and hands them to
 * `registerSigns`, which merges them into the same library the matcher, the
 * translator and the vocabulary list already read. No file in public/ is
 * written and nothing is rebuilt.
 *
 * Nothing here trains a model: the avatar plays the motion extracted from the
 * clips, exactly as it plays every shipped sign.
 */
import { registerSigns, type StudioSign } from '../signer/SignLibrary';

interface Listed {
  slug: string; gloss: string; name: string; words: string[]; skeleton: string; smplx: string;
}

/** Returns how many Studio signs are now live, or null if the server did not answer. */
export async function syncStudioSigns(api: string): Promise<number | null> {
  try {
    const r = await fetch(`${api}/studio/library`, { cache: 'no-store' });
    if (!r.ok) return null;
    const body = (await r.json()) as { signs?: Listed[] };
    const signs: StudioSign[] = (body.signs ?? []).map((s) => ({
      slug: s.slug, gloss: s.gloss, name: s.name, words: s.words,
      skeleton: `${api}${s.skeleton}`, smplx: `${api}${s.smplx}`,
    }));
    registerSigns(signs);
    return signs.length;
  } catch {
    return null;
  }
}
