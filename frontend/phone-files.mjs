// Copies the page of the buyer, with every file that it needs, from dist/ to phone/. The server for
// phones gets only that folder, so the files of the staff pages are not offered to the network.
// The build gives most files a new name each time, so they are found by who names whom.
import { cpSync, readdirSync, readFileSync } from 'node:fs';
import { basename, join, relative } from 'node:path';

const built = readdirSync('dist', { recursive: true, withFileTypes: true })
    .filter(entry => entry.isFile())
    .map(entry => relative('dist', join(entry.parentPath, entry.name)));
const namedIn = file => {
    const text = readFileSync(join('dist', file), 'latin1');
    return built.filter(name => text.includes(basename(name)));
};
// These files, and all that they lead to.
const reachedFrom = files => {
    const reached = new Set(files);
    // The loop also reaches what is added on the way.
    for (const file of reached) {
        namedIn(file).forEach(name => reached.add(name));
    }
    return reached;
};

// The service worker too, even if no file names it: a phone keeps the one it has until it gets another.
const needed = reachedFrom(['verify.html', 'verify-sw.js']);

// One file that names a staff page would bring all of that page along, so the build stops then.
const forBuyers = namedIn('verify.html');
const forStaff = namedIn('index.html');
const shared = reachedFrom(forStaff.filter(name => forBuyers.includes(name)));
const staffStart = ['index.html', ...forStaff.filter(name => !forBuyers.includes(name))];
const staffOnly = new Set([...staffStart, ...[...reachedFrom(staffStart)].filter(name => !shared.has(name))]);
const wrong = [...needed].filter(name => staffOnly.has(name));
if (wrong.length) {
    console.error(`Files of the staff pages would be offered to phones: ${wrong.join(', ')}`);
    process.exit(1);
}

for (const file of needed) {
    cpSync(join('dist', file), join('phone', file));
}
