// Turns a printed sheet into an image and reads its QR codes. All of it happens in the memory of a
// browser page, because the sheet holds scratch codes: nothing is written to a file.
import type { Browser } from '@playwright/test';
import { createRequire } from 'node:module';

const { resolve } = createRequire(import.meta.url);
// The place of a label on the sheet (src/theme.css), in millimetres.
const SHEET = { margin: 10, width: 95, height: 55, columns: 2, rows: 5 };

export interface Printed {
    pages: number;
    // One entry for each place on the first page, null where no QR code can be read.
    qrTexts: (string | null)[];
}

export async function readSheet(browser: Browser, pdf: Buffer): Promise<Printed> {
    const page = await browser.newPage();
    try {
        // Without the worker's own script, PDF.js uses the one that is already on the page.
        await page.addScriptTag({ path: resolve('pdfjs-dist/build/pdf.worker.min.mjs'), type: 'module' });
        await page.addScriptTag({ path: resolve('pdfjs-dist/build/pdf.min.mjs'), type: 'module' });
        await page.addScriptTag({ path: resolve('jsqr/dist/jsQR.js') });
        await page.waitForFunction(() => 'pdfjsLib' in globalThis && 'pdfjsWorker' in globalThis);
        return await page.evaluate(async ({ base64, sheet }) => {
            const { pdfjsLib, jsQR } = globalThis as unknown as {
                pdfjsLib: typeof import('pdfjs-dist');
                jsQR: typeof import('jsqr').default;
            };
            const data = Uint8Array.from(atob(base64), each => each.charCodeAt(0));
            const document_ = await pdfjsLib.getDocument({ data }).promise;
            const first = await document_.getPage(1);
            // 200 dots to the inch; a PDF counts 72.
            const viewport = first.getViewport({ scale: 200 / 72 });
            const canvas = document.createElement('canvas');
            canvas.width = viewport.width;
            canvas.height = viewport.height;
            await first.render({ canvas, viewport }).promise;
            const context = canvas.getContext('2d')!;
            const mm = 200 / 25.4;
            const qrTexts = Array.from({ length: sheet.columns * sheet.rows }, (_, at) => {
                const { width, height, data } = context.getImageData(
                    (sheet.margin + at % sheet.columns * sheet.width) * mm, (sheet.margin + Math.floor(at / sheet.columns) * sheet.height) * mm,
                    sheet.width * mm, sheet.height * mm);
                return jsQR(data, width, height)?.data ?? null;
            });
            return { pages: document_.numPages, qrTexts };
        }, { base64: pdf.toString('base64'), sheet: SHEET });
    } finally {
        await page.close();
    }
}
