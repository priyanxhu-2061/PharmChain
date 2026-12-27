import { build, type Rolldown } from 'vite';
import { expect, test } from 'vitest';

// Looks at the files that the build makes, not at the sources: a shared file could bring staff
// code along that nobody imports here.
test('the page of the buyer loads no file with code of the staff pages', async () => {
    const { output } = await build({ logLevel: 'silent', build: { write: false } }) as Rolldown.RolldownOutput;
    const chunks = new Map(output.filter(file => file.type === 'chunk').map(chunk => [chunk.fileName, chunk]));
    const loadedBy = (page: string) => {
        const files = new Set<string>();
        const take = (name: string) => {
            const chunk = chunks.get(name);
            if (chunk && !files.has(name)) {
                files.add(name);
                [...chunk.imports, ...chunk.dynamicImports].forEach(take);
            }
        };
        take([...chunks.values()].find(({ isEntry, facadeModuleId }) => isEntry && facadeModuleId?.endsWith(`/${page}`))!.fileName);
        return [...files].flatMap(name => chunks.get(name)!.moduleIds);
    };
    const OURS = /\/frontend\/(src\/(verify\/|components\/Notice\.tsx|theme\.css)|verify\.html)/;
    const PACKAGES = /\/node_modules\/(react|react-dom|scheduler|lucide-react|jsqr|@fontsource\/fira-sans)\//;
    // The build's own helpers have no file.
    const isAllowed = (id: string) => OURS.test(id) || PACKAGES.test(id) || !id.includes('/frontend/');

    const forBuyers = loadedBy('verify.html');
    expect(forBuyers.some(id => id.endsWith('/src/verify/VerifyApp.tsx'))).toBe(true);
    expect(forBuyers.filter(id => !isAllowed(id))).toEqual([]);
    // The same rule does find the staff pages, and they do not carry the scanner.
    const forStaff = loadedBy('index.html');
    expect(forStaff.some(id => !isAllowed(id))).toBe(true);
    expect(forStaff.filter(id => /\/src\/verify\/|jsqr/.test(id))).toEqual([]);
}, 60_000);
