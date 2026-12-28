// The simulated camera of a browser: Chromium takes its picture from a file, over and over. The file is
// in a folder that only this user can open, and goes when the test ends, also when it fails.
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import qrcode from 'qrcode-generator';

// A picture is the brightness of each point, line by line, one byte each, in base64.
export const PICTURE = { width: 640, height: 480 };

// Gives the path of the file. Its folder is noted in "folders" before anything is in it.
export async function writeCamera(picture: string, folders: string[]): Promise<string> {
    const folder = await mkdtemp(join(tmpdir(), 'medishield-camera-'));
    folders.push(folder);
    const { width, height } = PICTURE;
    // YUV4MPEG2 with one frame: brightness, then the two colours at half the size, which are grey here.
    const file = join(folder, 'camera.y4m');
    await writeFile(file, Buffer.concat([
        Buffer.from(`YUV4MPEG2 W${width} H${height} F10:1 Ip A1:1 C420jpeg\nFRAME\n`), Buffer.from(picture, 'base64'), Buffer.alloc(width * height / 2, 128),
    ]), { mode: 0o600 });
    return file;
}

export const removeCamera = (folders: string[]) => Promise.all(folders.map(folder => rm(folder, { recursive: true, force: true })));

// A picture of any other QR code.
export function pictureOf(text: string): string {
    const code = qrcode(0, 'M');
    code.addData(text);
    code.make();
    const { width, height } = PICTURE;
    const modules = code.getModuleCount();
    const size = Math.floor(height * 0.8 / modules);
    const [left, top] = [width, height].map(side => Math.floor((side - size * modules) / 2));
    const picture = Buffer.alloc(width * height, 255);
    for (let y = 0; y < size * modules; y++) {
        for (let x = 0; x < size * modules; x++) {
            if (code.isDark(Math.floor(y / size), Math.floor(x / size))) {
                picture[(top + y) * width + left + x] = 0;
            }
        }
    }
    return picture.toString('base64');
}
