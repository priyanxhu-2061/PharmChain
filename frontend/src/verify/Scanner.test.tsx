import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { Scanner } from './Scanner';
import { label } from './testing';

const decode = vi.hoisted(() => vi.fn());
vi.mock('jsqr', () => ({ default: decode }));

const track = { stop: vi.fn(), onended: null as (() => void) | null };
const stream = { getTracks: () => [track], getVideoTracks: () => [track] };
const getUserMedia = vi.fn();
const drawImage = vi.fn();
const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
let hidden = false;
const hide = (value: boolean) => act(async () => {
    hidden = value;
    document.dispatchEvent(new Event('visibilitychange'));
});

beforeEach(() => {
    vi.useFakeTimers();
    hidden = false;
    track.stop.mockClear();
    decode.mockReset().mockReturnValue(null);
    drawImage.mockClear();
    getUserMedia.mockReset().mockResolvedValue(stream);
    vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } });
    vi.spyOn(document, 'hidden', 'get').mockImplementation(() => hidden);
    vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue();
    vi.spyOn(HTMLVideoElement.prototype, 'videoWidth', 'get').mockReturnValue(1080);
    vi.spyOn(HTMLVideoElement.prototype, 'videoHeight', 'get').mockReturnValue(1920);
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
        drawImage, getImageData: (_x: number, _y: number, width: number, height: number) => ({ data: new Uint8ClampedArray(4), width, height }),
    } as never);
});
afterEach(() => void vi.useRealTimers());

async function open() {
    const onLabel = vi.fn();
    const onLeave = vi.fn();
    const view = render(<Scanner onLabel={onLabel} onLeave={onLeave}/>);
    await pass(0);
    return { onLabel, onLeave, ...view };
}

test('the rear camera is asked for as a wish, and never the microphone', async () => {
    const { container } = await open();
    const [asked] = getUserMedia.mock.calls[0];
    expect(asked.video.facingMode).toEqual({ ideal: 'environment' });
    expect(asked.audio).toBeFalsy();
    const video = container.querySelector('video')!;
    expect(video.muted).toBe(true);
    expect(video.hasAttribute('playsinline')).toBe(true);
});

test('at most five pictures a second are read, the longer side reduced to 800', async () => {
    await open();
    decode.mockClear();
    await pass(1000);
    expect(decode.mock.calls.length).toBeGreaterThanOrEqual(4);
    expect(decode.mock.calls.length).toBeLessThanOrEqual(5);
    expect(decode.mock.calls[0].slice(1, 3)).toEqual([450, 800]);
});

test('a label is passed on once and stops the camera', async () => {
    const { onLabel } = await open();
    decode.mockReturnValue({ data: `https://192.168.1.20:5174/verify#${label()}` });
    await pass(1000);
    expect(onLabel.mock.calls).toEqual([[label()]]);
    expect(track.stop).toHaveBeenCalled();
});

test('another QR code is named as such, never opened, and the camera goes on', async () => {
    const opened = vi.spyOn(window, 'open');
    const { onLabel, container } = await open();
    decode.mockReturnValue({ data: 'https://evil.example/pay' });
    await pass(1000);
    expect(screen.getByRole('status').textContent).toMatch(/not a MediShield label/);
    expect(container.innerHTML).not.toContain('evil.example');
    expect(container.querySelector('a')).toBeNull();
    expect(opened).not.toHaveBeenCalled();
    expect(window.location.pathname).toBe('/');
    expect(onLabel).not.toHaveBeenCalled();
    expect(track.stop).not.toHaveBeenCalled();
    decode.mockReturnValue({ data: `#${label()}` });
    await pass(400);
    expect(onLabel).toHaveBeenCalledOnce();
});

test('the camera stops when the user leaves, also while the browser still asks', async () => {
    const first = await open();
    first.unmount();
    expect(track.stop).toHaveBeenCalledOnce();

    let allow!: (value: unknown) => void;
    getUserMedia.mockReturnValue(new Promise(done => (allow = done)));
    const second = await open();
    second.unmount();
    await act(async () => allow(stream));
    expect(track.stop).toHaveBeenCalledTimes(2);
});

test('the camera stops while the page is hidden and starts again after', async () => {
    await open();
    await hide(true);
    expect(track.stop).toHaveBeenCalledOnce();
    decode.mockClear();
    await pass(1000);
    expect(decode).not.toHaveBeenCalled();
    await hide(false);
    await pass(400);
    expect(getUserMedia).toHaveBeenCalledTimes(2);
    expect(decode).toHaveBeenCalled();
});

test('a late permission does not take the picture from a newer one', async () => {
    let allow!: (value: unknown) => void;
    getUserMedia.mockReturnValueOnce(new Promise(done => (allow = done)));
    const { container } = await open();
    await hide(true);
    await hide(false);
    await act(async () => allow({ ...stream, getTracks: () => [{ stop: vi.fn() }] }));
    expect(container.querySelector('video')!.srcObject).toBe(stream);
});

test.each([
    ['NotAllowedError', /not allowed to use the camera/], ['NotFoundError', /no camera/], ['NotReadableError', /Another app/], ['OddError', /could not be started/],
])('%s is explained in plain words, with another way and a new attempt', async (name, words) => {
    getUserMedia.mockRejectedValueOnce(new DOMException('internal words', name));
    await open();
    const alert = screen.getByRole('alert');
    expect(alert.textContent).toMatch(words);
    expect(alert.textContent).toMatch(/phone's own camera app/);
    expect(alert.textContent).not.toMatch(/internal words|Error/);
    fireEvent.click(screen.getByRole('button', { name: 'Try the camera again' }));
    await pass(0);
    expect(screen.queryByRole('alert')).toBeNull();
    expect(getUserMedia).toHaveBeenCalledTimes(2);
});

test('a page that was not opened securely has no camera, and says so', async () => {
    vi.stubGlobal('navigator', {});
    await open();
    expect(screen.getByRole('alert').textContent).toMatch(/not opened over a secure connection/);
});

test('a camera that another app takes away is reported', async () => {
    await open();
    act(() => track.onended!());
    expect(screen.getByRole('alert').textContent).toMatch(/Another app/);
});
