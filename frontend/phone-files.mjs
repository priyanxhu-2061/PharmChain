// Copies the page of the buyer, with every file that it needs, from dist/ to phone/. The server for
// phones gets only that folder, so the files of the staff pages are not offered to the network.
// The build gives most files a new name each time, so they are found by who names whom.
import { cpSync, readdirSync, readFileSync } from 'node:fs';
import { basename, join, relative } from 'node:path';

const built = readdirSync('dist', { recursive: true, withFileTypes: true })
    .filter(entry => entry.isFile())
    .map(entry => relative('dist', join(entry.parentPath, entry.name)));
const needed = new Set(['verify.html']);
// The loop also reaches what is added on the way.
for (const file of needed) {
    const text = readFileSync(join('dist', file), 'latin1');
    built.filter(name => text.includes(basename(name))).forEach(name => needed.add(name));
}
for (const file of needed) {
    cpSync(join('dist', file), join('phone', file));
}
