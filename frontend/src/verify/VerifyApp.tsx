import { QrCode } from 'lucide-react';
import { useEffect, useEffectEvent, useLayoutEffect, useRef } from 'react';
import { Notice } from '../components/Notice';
import { CodeForm } from './CodeForm';
import { labelFrom } from './label';
import { LimitedResult } from './offline/LimitedResult';
import { Result } from './Result';
import { Scanner } from './Scanner';
import { Screen } from './Screen';
import { TEXTS } from './texts';
import { useCheck } from './useCheck';

const ADDRESS = '/verify';

export function VerifyApp() {
    const check = useCheck();
    const { screen, view } = check;
    const main = useRef<HTMLElement>(null);

    // Takes what stands after "#" out of the address, and starts with it. A reload or a shared address
    // then does not repeat the check: to scan the pack once more is one step. Says whether there was any.
    const readAddress = useEffectEvent(() => {
        const { hash } = window.location;
        if (!hash) {
            return false;
        }
        window.history.replaceState(null, '', ADDRESS);
        const label = labelFrom(hash);
        if (label) {
            check.begin(label);
        } else {
            check.start(true);
        }
        return true;
    });
    // Any step back leads to the start: neither an old result nor a code comes back.
    const stepBack = useEffectEvent(() => {
        if (!readAddress()) {
            check.start();
        }
    });
    // Before the first drawing, so that the start does not flash up.
    useLayoutEffect(() => {
        readAddress();
        const onHash = () => void readAddress();
        window.addEventListener('hashchange', onHash);
        window.addEventListener('popstate', stepBack);
        return () => {
            window.removeEventListener('hashchange', onHash);
            window.removeEventListener('popstate', stepBack);
        };
    }, []);

    // Not on the first screen, where the reader begins at the top anyway.
    const seen = useRef(0);
    useEffect(() => {
        if (seen.current !== view) {
            seen.current = view;
            main.current?.scrollIntoView();
            main.current?.querySelector('h1')?.focus({ preventScroll: true });
        }
    }, [view]);

    // One entry in the browser's history, so that the phone's back button closes the scanner or the
    // check and does not leave the page.
    function scan() {
        if (!window.history.state?.inCheck) {
            window.history.pushState({ inCheck: true }, '');
        }
        check.openScanner();
    }
    function leave() {
        if (window.history.state?.inCheck) {
            window.history.back();
        } else {
            check.start();
        }
    }

    function content() {
        switch (screen.at) {
            case 'start':
                return <Start noLabel={screen.noLabel} onScan={scan}/>;
            case 'scanner':
                return <Scanner onLabel={check.begin} onLeave={leave}/>;
            case 'asking':
                return <Screen title={TEXTS.asking.title}><p>{TEXTS.asking.wait}</p></Screen>;
            case 'failed':
                return (
                    <Screen title={TEXTS.failed.title}>
                        <p>{TEXTS.problems[screen.problem]}</p>
                        <button type="button" className="btn btn-wide mt-6" onClick={check.askLabelAgain}>{TEXTS.failed.again}</button>
                    </Screen>
                );
            case 'limited':
                return <LimitedResult limited={screen.limited} onAgain={check.askLabelAgain} onLeave={leave}/>;
            case 'code':
                return (
                    <CodeForm check={screen.check} kept={screen.kept} problem={screen.problem} code={check.code} sending={check.sending}
                        onCode={check.setCode} onSend={() => void check.sendCode()}/>
                );
            case 'result': {
                const again = { WRONG_CODE: check.enterAgain, NO_SALE: () => void check.sendCode(), WAITING: () => void check.sendCode() };
                return (
                    <Result check={screen.check} unanswered={screen.unanswered} sending={check.sending}
                        onAgain={again[screen.check.result as keyof typeof again]} onLeave={leave}/>
                );
            }
        }
    }
    return (
        <main ref={main} className="mx-auto max-w-xl px-4 py-6 text-[18px]">
            <p className="mb-4 font-semibold text-quiet">{TEXTS.product}</p>
            {content()}
        </main>
    );
}

function Start({ noLabel, onScan }: { noLabel: boolean; onScan: () => void }) {
    const words = TEXTS.start;
    return (
        <Screen title={words.title}>
            {noLabel && <Notice tone="warning" title={words.noLabelTitle}>{words.noLabel}</Notice>}
            <button type="button" className="btn btn-wide mt-4" onClick={onScan}><QrCode size={26} aria-hidden/>{words.scan}</button>
            <ol className="mt-8 list-decimal space-y-3 pl-7">{words.steps.map(step => <li key={step} className="pl-1">{step}</li>)}</ol>
        </Screen>
    );
}
