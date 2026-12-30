// Export the roster animation map so the preview tool renders the same ranges.
import { mkdirSync, writeFileSync } from 'node:fs';
import { ROSTER } from '../js/data.js';

mkdirSync('tmp_contact', { recursive: true });
const out = {};
for (const fighter of ROSTER) out[fighter.id] = { meta: fighter.meta, sheet: fighter.sheet, anims: fighter.anims };
writeFileSync('tmp_contact/anims.json', JSON.stringify(out, null, 2));
console.log(`wrote ${Object.keys(out).length} fighters`);
