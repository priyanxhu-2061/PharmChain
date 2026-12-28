// Turns a printed sheet into an image and reads its QR codes. All of it happens in the memory of a
// browser page, because the sheet holds scratch codes: nothing is written to a file. What leaves the
// page are the texts of the QR codes and pictures of nothing but them, which are no secret.
import type { Browser } from '@playwright/test';
import { createRequire } from 'node:module';
import { PICTURE } from './camera';

const { resolve } = createRequire(import.meta.url);
// The place of a label on the sheet (src/theme.css), in millimetres.
const SHEET = { margin: 10, width: 95, height: 55, columns: 2, rows: 5 };

export interface Printed {
    pages: number;
    // One entry for each place on the first page, null where no QR code can be read.
    qrTexts: (string | null)[];
    // The same QR codes as a camera would see them, in the form that camera.ts writes to a file.
    pictures: (string | null)[];
}

export async function readSheet(browser: Browser, pdf: Buffer): Promise<Printed> {
    const page = await browser.newPage();
    try {
        // Without the worker's own script, PDF.js uses the one that is already on the page.
        await page.addScriptTag({ path: resolve('pdfjs-dist/build/pdf.worker.min.mjs'), type: 'module' });
        await page.addScriptTag({ path: resolve('pdfjs-dist/build/pdf.min.mjs'), type: 'module' });
        await page.addScriptTag({ path: resolve('jsqr/dist/jsQR.js') });
        await page.waitForFunction(() => 'pdfjsLib' in globalThis && 'pdfjsWorker' in globalThis);
        return await page.evaluate(async ({ base64, sheet, picture }) => {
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
            // A white picture with the QR code in the middle. Three of its four modules of white border
            // come along, and nothing that stands beside it.
            const pictureOf = (left: number, top: number, { location, version }: import('jsqr').QRCode) => {
                const { topLeftCorner: from, bottomRightCorner: to } = location;
                const border = 3 * (to.x - from.x) / (17 + 4 * version);
                const seen = document.createElement('canvas');
                seen.width = picture.width;
                seen.height = picture.height;
                const paper = seen.getContext('2d')!;
                paper.fillStyle = 'white';
                paper.fillRect(0, 0, seen.width, seen.height);
                const size = picture.height * 0.9;
                paper.drawImage(canvas, left + from.x - border, top + from.y - border, to.x - from.x + 2 * border, to.y - from.y + 2 * border,
                    (seen.width - size) / 2, (seen.height - size) / 2, size, size);
                // Black and white: one of the three colours is enough.
                const light = paper.getImageData(0, 0, seen.width, seen.height).data.filter((_, at) => at % 4 === 0);
                return btoa(Array.from(light, each => String.fromCharCode(each)).join(''));
            };
            const found = Array.from({ length: sheet.columns * sheet.rows }, (_, at) => {
                const left = (sheet.margin + at % sheet.columns * sheet.width) * mm;
                const top = (sheet.margin + Math.floor(at / sheet.columns) * sheet.height) * mm;
                const { width, height, data } = context.getImageData(left, top, sheet.width * mm, sheet.height * mm);
                const code = jsQR(data, width, height);
                return code && { text: code.data, picture: pictureOf(left, top, code) };
            });
            return {
                pages: document_.numPages,
                qrTexts: found.map(code => code && code.text),
                pictures: found.map(code => code && code.picture),
            };
        }, { base64: pdf.toString('base64'), sheet: SHEET, picture: PICTURE });
    } finally {
        await page.close();
    }
}
