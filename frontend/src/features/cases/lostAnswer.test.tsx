import { renderHook } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import { ApiError } from '../../api/client';
import { closedCase, examined, openCase } from '../../test/review';
import { useFindingOut } from './lostAnswer';

type Given = Parameters<typeof useFindingOut>;

// A write that keeps its state whatever is asked of it.
function stuck(state: string, error?: unknown) {
    const nothing = () => {};
    return {
        write: { state, error, submit: nothing, retry: nothing, reset: nothing, forget: nothing, forgetLatest: nothing },
        dialog: { shown: true, close: vi.fn() }, caseId: 'case-1', clear: vi.fn(),
    };
}
const reading = { fresh: true, failed: false, again: () => {} };
const lost = () => new Error('no answer');
const conflict = () => new ApiError(409, 'CONFLICT', 'stopped');

test.each([
    ['a lost opening', 'open', 'unknown', lost], ['a lost closing', 'close', 'unknown', lost], ['a stopped closing', 'close', 'refused', conflict],
] as const)('%s is settled once, also if the write cannot be reset', (_, action, state, error) => {
    const step = stuck(state, error());
    const [opening, closing] = action === 'open' ? [step, stuck('idle')] : [stuck('idle'), step];
    const pack = examined({ cases: [action === 'open' ? openCase() : closedCase()] });
    let drawn = 0;
    const { result, rerender } = renderHook(() => {
        // Without this, a loop would hang the test and not fail it.
        if (++drawn > 20) {
            throw new Error('drawn without end');
        }
        return useFindingOut(opening as unknown as Given[0], closing as unknown as Given[1], pack, reading);
    });
    const first = result.current.found;
    expect(first).toMatchObject({ action, stored: { id: 'case-1' } });
    rerender();
    expect(result.current.found).toBe(first);
    expect(step.dialog.close).toHaveBeenCalledTimes(1);
    // The next answer is another one.
    step.write.error = error();
    rerender();
    expect(result.current.found).not.toBe(first);
});
