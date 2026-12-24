import { render } from '@testing-library/react';
import jsQR from 'jsqr';
import { expect, test } from 'vitest';
import { qrSvg } from './qrSvg';

// Paints the path as a browser would, four pixels to a module.
function pixels(svg: SVGSVGElement) {
    const size = svg.viewBox.baseVal ? svg.viewBox.baseVal.width : Number(svg.getAttribute('viewBox')!.split(' ')[2]);
    const wide = size * 4;
    const image = new Uint8ClampedArray(wide * wide * 4).fill(255);
    for (const [, x, y, run] of svg.querySelector('path')!.getAttribute('d')!.matchAll(/M(\d+) (\d+)h(\d+)v1h-\d+z/g)) {
        for (let row = Number(y) * 4; row < Number(y) * 4 + 4; row++) {
            for (let column = Number(x) * 4; column < (Number(x) + Number(run)) * 4; column++) {
                image.fill(0, (row * wide + column) * 4, (row * wide + column) * 4 + 3);
            }
        }
    }
    return { image, wide, size };
}

test('a text as long as that of a label can be read back, with the empty border around it', () => {
    const start = 'https://localhost:5173/verify#';
    // Base64url, as in a real label: small letters force the byte mode.
    const text = start + Array.from({ length: 264 - start.length }, (_, at) => 'abcXYZ019-_.'[(at * 7) % 12]).join('');
    const { container } = render(qrSvg(text, 'QR code'));
    const svg = container.querySelector('svg')!;
    const { image, wide, size } = pixels(svg);
    expect(text).toHaveLength(264);
    // 65 modules and 4 on each side.
    expect(size).toBe(73);
    expect(jsQR(image, wide, wide)?.data).toBe(text);
    const starts = [...svg.querySelector('path')!.getAttribute('d')!.matchAll(/M(\d+) (\d+)h(\d+)/g)];
    expect(Math.min(...starts.map(([, x]) => Number(x)))).toBe(4);
    expect(Math.min(...starts.map(([, , y]) => Number(y)))).toBe(4);
    expect(Math.max(...starts.map(([, x, , run]) => Number(x) + Number(run)))).toBe(69);
});
