import { cleanup } from '@testing-library/react';
import { afterEach, beforeEach, expect, vi } from 'vitest';

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

// jsdom knows <dialog> but not its methods. The browser's own focus trap is not imitated.
HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
};
HTMLDialogElement.prototype.close = function () {
    if (this.open) {
        this.open = false;
        setTimeout(() => this.dispatchEvent(new Event('close')));
    }
};

// jsdom draws nothing, so there is nothing to scroll. Newer browsers answer with a promise, which
// must not become the clean-up function of an effect.
Element.prototype.scrollIntoView = () => Promise.resolve();

// A warning of React or of a library fails the test that caused it.
const said: unknown[][] = [];
beforeEach(() => {
    for (const level of ['error', 'warn'] as const) {
        vi.spyOn(console, level).mockImplementation((...words) => void said.push(words));
    }
});

afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    window.history.replaceState(null, '', '/');
    expect(said.splice(0)).toEqual([]);
});
