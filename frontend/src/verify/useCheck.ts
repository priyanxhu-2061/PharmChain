// One check of a pack, from its label to the result, and what of it is kept: in memory only.
//
// Not useWrite() of the staff pages. Its rules decide when a new key could do a write twice, and end
// some of them with "ask the operator". Here a new key is always safe, because the server knows the
// device again. So the rule is short: the key stays only while the outcome is unknown.
import { useRef, useState } from 'react';
import { ask, type Check, type Problem } from './ask';
import { normalise } from './code';
import { type Device, device } from './device';
import { type Limited, limitedCheck } from './offline/limited';

export type Screen =
    | { at: 'start'; noLabel: boolean }
    | { at: 'scanner' }
    | { at: 'asking' }
    // The label was not judged.
    | { at: 'failed'; problem: Problem }
    // Neither, but the stored list says a little about it.
    | { at: 'limited'; limited: Limited }
    | { at: 'code'; check: Check; kept: boolean; problem?: Problem }
    // unanswered: no answer came, and WAITING is this page's own word for it.
    | { at: 'result'; check: Check; unanswered: boolean };

// After these the same code can be of use again. After any other result it is forgotten.
const NOT_FINAL: Check['result'][] = ['WAITING', 'WRONG_CODE', 'NO_SALE'];

interface Subject {
    label: string;
    device: Device;
    // The last answer about this label, for the pack that it names.
    known?: Check;
    // Of the request whose outcome is unknown. From there the page leads only to asking again or to
    // another pack, so it never goes with another code.
    key?: string;
}

export function useCheck() {
    // "view" counts the screens, so that the same one shown again counts as a new one.
    const [{ screen, view }, setShown] = useState<{ screen: Screen; view: number }>({ screen: { at: 'start', noLabel: false }, view: 0 });
    const [code, setCode] = useState('');
    const [sending, setSending] = useState(false);
    const subject = useRef<Subject | null>(null);
    // A ref, because a second click can come before React has drawn the first.
    const busy = useRef(false);

    const show = (next: Screen) => setShown(before => ({ screen: next, view: before.view + 1 }));

    // An answer about an earlier label finds another subject here, and is ignored.
    function change(next: Subject | null) {
        subject.current = next;
        busy.current = false;
        setSending(false);
        setCode('');
    }

    async function sendLabel(about: Subject) {
        if (busy.current) {
            return;
        }
        busy.current = true;
        show({ at: 'asking' });
        const answer = await ask('scan', { label: about.label, device: about.device.secret });
        // Only for a label: a code that got no answer may be used up, so nothing else is said of it.
        const limited = answer === 'NO_ANSWER' && subject.current === about ? await limitedCheck(about.label) : null;
        if (subject.current !== about) {
            return;
        }
        busy.current = false;
        if (typeof answer === 'string') {
            show(limited ? { at: 'limited', limited } : { at: 'failed', problem: answer });
            return;
        }
        about.known = answer;
        show(answer.result === 'READY' ? { at: 'code', check: answer, kept: about.device.kept } : { at: 'result', check: answer, unanswered: false });
    }

    async function sendCode() {
        const about = subject.current;
        if (!about?.known || busy.current) {
            return;
        }
        busy.current = true;
        setSending(true);
        about.key ??= crypto.randomUUID();
        const answer = await ask('redeem', { label: about.label, device: about.device.secret, code: normalise(code) }, about.key);
        if (subject.current !== about) {
            return;
        }
        busy.current = false;
        setSending(false);
        if (answer === 'NO_ANSWER') {
            show({ at: 'result', check: { ...about.known, result: 'WAITING', reference: null }, unanswered: true });
            return;
        }
        if (typeof answer === 'string') {
            about.key = undefined;
            const form: Screen = { at: 'code', check: about.known, kept: about.device.kept, problem: answer };
            // On the form it is no new screen: the focus stays where it is, and the message is read out.
            setShown(before => ({ screen: form, view: before.screen.at === 'code' ? before.view : before.view + 1 }));
            return;
        }
        about.known = answer;
        if (answer.result !== 'WAITING') {
            about.key = undefined;
        }
        if (!NOT_FINAL.includes(answer.result)) {
            setCode('');
        }
        show({ at: 'result', check: answer, unanswered: false });
    }

    return {
        screen, view, code, setCode, sending, sendCode,
        start(noLabel = false) {
            change(null);
            show({ at: 'start', noLabel });
        },
        openScanner() {
            change(null);
            show({ at: 'scanner' });
        },
        begin(label: string) {
            const next = { label, device: device() };
            change(next);
            void sendLabel(next);
        },
        askLabelAgain() {
            if (subject.current) {
                void sendLabel(subject.current);
            }
        },
        enterAgain() {
            const about = subject.current;
            if (about?.known) {
                show({ at: 'code', check: about.known, kept: about.device.kept });
            }
        },
    };
}
