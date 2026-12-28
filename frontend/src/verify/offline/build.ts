// Part of the build (vite.config.ts): makes /verify-sw.js from sw.ts, with the list of the files that
// the page of the buyer needs without a connection. The list comes from the build itself, so nobody
// has to keep it in step. phone-files.mjs stops the build if a file of the staff pages is on it.
import { createHash } from 'node:crypto';
import { build, type Plugin, type Rolldown } from 'vite';

const PAGE = 'verify.html';

// Old browsers take the fonts in WOFF, but they have no service worker. This page writes with Latin
// letters. For any other letter without a connection, the phone's own font is good enough.
const isNeeded = (file: string) => !/\.woff2?$/.test(file) || /-latin-\d+-.*\.woff2$/.test(file);

function filesOf(page: string, bundle: Rolldown.OutputBundle): string[] {
    const files = new Set<string>();
    const take = (name: string) => {
        const chunk = bundle[name];
        if (chunk?.type !== 'chunk' || files.has(name)) {
            return;
        }
        files.add(name);
        chunk.viteMetadata?.importedCss.forEach(file => files.add(file));
        chunk.viteMetadata?.importedAssets.forEach(file => files.add(file));
        [...chunk.imports, ...chunk.dynamicImports].forEach(take);
    };
    const start = Object.values(bundle).find(file => file.type === 'chunk' && file.isEntry && file.facadeModuleId?.endsWith(`/${page}`));
    if (!start || !bundle[page]) {
        throw new Error(`the build has no ${page}`);
    }
    take(start.fileName);
    return [...files].filter(isNeeded).sort();
}

export function offline(): Plugin {
    return {
        name: 'medishield-offline',
        apply: 'build',
        generateBundle: {
            // After everything that still changes a file.
            order: 'post',
            async handler(_, bundle) {
                const hashOf = (name: string) => {
                    const file = bundle[name];
                    return `sha256-${createHash('sha256').update(file.type === 'chunk' ? file.code : file.source).digest('base64')}`;
                };
                const files = Object.fromEntries([
                    // The server gives the page at this address only.
                    ['/verify', hashOf(PAGE)], ...filesOf(PAGE, bundle).map(name => [`/${name}`, hashOf(name)]),
                ]);
                // One plain script: a service worker cannot share files with the page in every browser.
                const { output: [worker] } = await build({
                    configFile: false, logLevel: 'silent', publicDir: false,
                    build: { write: false, rolldownOptions: { input: 'src/verify/offline/sw.ts', output: { format: 'iife' } } },
                }) as Rolldown.RolldownOutput;
                const list = JSON.stringify(files);
                // The same contents give the same script, so the browser does not install it again.
                const version = createHash('sha256').update(list + worker.code).digest('hex').slice(0, 16);
                this.emitFile({ type: 'asset', fileName: 'verify-sw.js', source: `const FILES=${list},VERSION="${version}";\n${worker.code}` });
            },
        },
    };
}
