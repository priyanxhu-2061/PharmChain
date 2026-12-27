import { useRef, useState } from 'react';
import { Notice } from '../components/Notice';
import { labelFrom } from './label';
import { Screen } from './Screen';
import { TEXTS } from './texts';
import { useCamera } from './useCamera';

export function Scanner({ onLabel, onLeave }: { onLabel: (label: string) => void; onLeave: () => void }) {
    const video = useRef<HTMLVideoElement>(null);
    const [sawAnother, setSawAnother] = useState(false);
    const { problem, retry } = useCamera(video, text => {
        const label = labelFrom(text);
        if (label) {
            onLabel(label);
        } else {
            // Whatever it holds, it is neither shown nor opened.
            setSawAnother(true);
        }
        return label !== null;
    });
    const words = TEXTS.scanner;
    return (
        <Screen title={words.title}>
            {problem
                ? <Notice tone="error" title={TEXTS.camera[problem].title} action={{ label: words.cameraAgain, run: retry }}>{TEXTS.camera[problem].advice}</Notice>
                : <p>{words.hint}</p>}
            {/* Always there, because the camera needs it before the first picture. */}
            <video ref={video} muted playsInline aria-label={words.video} hidden={problem !== null}
                className="mt-4 aspect-square w-full rounded-md bg-ink object-cover sm:aspect-video"/>
            {sawAnother && !problem && <div className="mt-4"><Notice tone="warning" title={words.notALabelTitle}>{words.notALabel}</Notice></div>}
            <button type="button" className="btn btn-secondary btn-wide mt-6" onClick={onLeave}>{words.leave}</button>
        </Screen>
    );
}
