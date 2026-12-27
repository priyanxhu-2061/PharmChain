// The camera, and the reader of QR codes. The pictures stay in this page's memory, one at a time.
import jsQR from 'jsqr';
import { type RefObject, useEffect, useEffectEvent, useState, useSyncExternalStore } from 'react';

export type CameraProblem = 'NOT_SECURE' | 'REFUSED' | 'MISSING' | 'BUSY' | 'OTHER';
const BY_NAME: Record<string, CameraProblem> = {
    NotAllowedError: 'REFUSED', SecurityError: 'REFUSED', NotFoundError: 'MISSING', NotReadableError: 'BUSY', AbortError: 'BUSY',
};
const problemOf = (error: unknown) => (error instanceof DOMException && BY_NAME[error.name]) || 'OTHER';

// At most five pictures a second: the reading keeps a phone busy.
const PAUSE_MS = 200;
const LONGER_SIDE = 800;

function onVisibility(changed: () => void) {
    document.addEventListener('visibilitychange', changed);
    return () => document.removeEventListener('visibilitychange', changed);
}

// Runs while the component is on screen, the page is visible and no text was accepted. onText gets every
// text that is read, and says whether it is the one that was looked for.
export function useCamera(video: RefObject<HTMLVideoElement | null>, onText: (text: string) => boolean) {
    const [problem, setProblem] = useState<CameraProblem | null>(null);
    const hidden = useSyncExternalStore(onVisibility, () => document.hidden);
    const read = useEffectEvent(onText);

    useEffect(() => {
        const screen = video.current;
        if (hidden || problem || !screen) {
            return;
        }
        let stopped = false;
        let stream: MediaStream | undefined;
        let timer: number | undefined;

        function stop() {
            stopped = true;
            window.clearTimeout(timer);
            stream?.getTracks().forEach(track => track.stop());
            screen!.srcObject = null;
        }
        function fail(why: CameraProblem) {
            if (!stopped) {
                stop();
                setProblem(why);
            }
        }

        const canvas = document.createElement('canvas');
        const paper = canvas.getContext('2d', { willReadFrequently: true });
        function look() {
            const { videoWidth, videoHeight } = screen!;
            if (paper && videoWidth && videoHeight) {
                const scale = Math.min(1, LONGER_SIDE / Math.max(videoWidth, videoHeight));
                canvas.width = Math.round(videoWidth * scale);
                canvas.height = Math.round(videoHeight * scale);
                paper.drawImage(screen!, 0, 0, canvas.width, canvas.height);
                const { data, width, height } = paper.getImageData(0, 0, canvas.width, canvas.height);
                const text = jsQR(data, width, height, { inversionAttempts: 'dontInvert' })?.data;
                if (text && read(text)) {
                    stop();
                    return;
                }
            }
            timer = window.setTimeout(look, PAUSE_MS);
        }

        async function start() {
            // Browsers leave it out on a page that was not opened securely.
            if (!navigator.mediaDevices?.getUserMedia) {
                fail('NOT_SECURE');
                return;
            }
            try {
                // "ideal" is a wish: a computer has only a front camera. More pixels help to read a small code.
                stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 } } });
            } catch (error) {
                fail(problemOf(error));
                return;
            }
            // The user left while the browser was asking. Not stop(): the screen may show a newer picture.
            if (stopped) {
                stream.getTracks().forEach(track => track.stop());
                return;
            }
            // Another app took the camera, or it was unplugged.
            stream.getVideoTracks()[0].onended = () => fail('BUSY');
            screen!.srcObject = stream;
            try {
                await screen!.play();
            } catch {
                fail('OTHER');
                return;
            }
            if (!stopped) {
                look();
            }
        }
        void start();
        return stop;
    }, [video, hidden, problem]);

    return { problem, retry: () => setProblem(null) };
}
