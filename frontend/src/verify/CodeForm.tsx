import { useEffect, useId, useRef, useState } from 'react';
import { Notice } from '../components/Notice';
import type { Check, Problem } from './ask';
import { CODE_LENGTH, normalise, wrongLetters } from './code';
import { Pack } from './Pack';
import { Remarks, remarksOn } from './Remarks';
import { Screen } from './Screen';
import { TEXTS } from './texts';

const words = TEXTS.code;

function mistakeIn(typed: string): string | null {
    const code = normalise(typed);
    const wrong = wrongLetters(code);
    if (!code) {
        return words.missing;
    }
    if (wrong.length > 0) {
        return words.wrongLetter(wrong);
    }
    return code.length === CODE_LENGTH ? null : words.wrongLength(code.length);
}

interface Props {
    check: Check;
    // Whether the browser stores the device's secret.
    kept: boolean;
    problem?: Problem;
    code: string;
    sending: boolean;
    onCode: (code: string) => void;
    onSend: () => void;
}

export function CodeForm({ check, kept, problem, code, sending, onCode, onSend }: Props) {
    const id = useId();
    const input = useRef<HTMLInputElement>(null);
    const [mistake, setMistake] = useState<{ text: string; inField: boolean } | null>(null);
    // After the drawing, so that a screen reader finds the message as the field's description.
    useEffect(() => {
        if (mistake) {
            input.current?.focus();
        }
    }, [mistake]);

    function send() {
        const found = mistakeIn(code);
        if (found) {
            setMistake({ text: found, inField: document.activeElement === input.current });
        } else {
            onSend();
        }
    }

    return (
        <Screen title={words.title}>
            <Remarks remarks={remarksOn(check)}/>
            {check.pack && <Pack pack={check.pack}/>}
            {check.pack && <p className="mt-2">{TEXTS.pack.compare}</p>}
            {!kept && <div className="mt-4"><Notice tone="warning" title={words.notKeptTitle}>{words.notKept}</Notice></div>}
            <form className="mt-6" noValidate onSubmit={event => {
                event.preventDefault();
                send();
            }}>
                <label htmlFor={id} className="font-semibold">{words.label}</label>
                <p id={`${id}-hint`} className="text-quiet">{words.hint} {words.once}</p>
                {/* No name: the browser then never sends or remembers it by itself. */}
                <input ref={input} id={id} type="text" value={code} readOnly={sending}
                    autoComplete="off" autoCapitalize="characters" autoCorrect="off" spellCheck={false} enterKeyHint="go"
                    aria-describedby={mistake ? `${id}-hint ${id}-mistake` : `${id}-hint`} aria-invalid={mistake ? true : undefined}
                    className="input min-h-[56px] font-mono text-[24px] tracking-[2px] uppercase"
                    onChange={event => {
                        onCode(event.target.value);
                        setMistake(null);
                    }}/>
                {/* Read out with the field when the focus moves there. After Enter it is there already, so the
                    message has to speak for itself; both would read it twice. */}
                {mistake && <p id={`${id}-mistake`} role={mistake.inField ? 'alert' : undefined} className="mt-1 font-semibold text-bad">{mistake.text}</p>}
                {problem && !sending && <div className="mt-4"><Notice tone="error" title={TEXTS.failed.title}>{TEXTS.problems[problem]}</Notice></div>}
                {/* aria-disabled keeps the focus on the button, which "disabled" would lose. */}
                <button type="submit" className="btn btn-wide mt-4" aria-disabled={sending}>{sending ? words.checking : words.check}</button>
                <p role="status" className="mt-2">{sending && words.wait}</p>
            </form>
        </Screen>
    );
}
