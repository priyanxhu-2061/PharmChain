import qrcode from 'qrcode-generator';

// The empty border that a reader needs around the code, in modules.
const QUIET = 4;

// The QR code of a text as one path, each run of dark modules as one bar. Error correction M.
// "name" is what a screen reader says: never the text, which belongs in the code only.
export function qrSvg(text: string, name: string) {
    const code = qrcode(0, 'M');
    code.addData(text, 'Byte');
    code.make();
    const count = code.getModuleCount();
    let path = '';
    for (let y = 0; y < count; y++) {
        for (let x = 0; x < count; x++) {
            const start = x;
            while (x < count && code.isDark(y, x)) {
                x++;
            }
            if (x > start) {
                path += `M${start + QUIET} ${y + QUIET}h${x - start}v1h${start - x}z`;
            }
        }
    }
    const size = count + 2 * QUIET;
    return (
        <svg viewBox={`0 0 ${size} ${size}`} shapeRendering="crispEdges" role="img" aria-label={name} className="label-qr">
            <path d={path}/>
        </svg>
    );
}
