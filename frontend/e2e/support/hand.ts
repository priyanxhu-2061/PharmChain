// How a person works a page: with the mouse, or with the keyboard alone. The steps in steps.ts are
// the same for both.
import { expect, type Locator } from '@playwright/test';

export interface Hand {
    press(target: Locator): Promise<void>;
    tick(box: Locator): Promise<void>;
    write(field: Locator, text: string): Promise<void>;
    // YYYY-MM-DD, with the same number for month and day: which of them is typed first depends on the
    // language of the computer.
    date(field: Locator, date: string): Promise<void>;
    choose(list: Locator, option: string): Promise<void>;
    // One radio button of a group.
    pick(group: Locator, name: string): Promise<void>;
}

export const mouse: Hand = {
    press: target => target.click(),
    tick: box => box.check(),
    write: (field, text) => field.fill(text),
    date: (field, date) => field.fill(date),
    choose: async (list, option) => void await list.selectOption({ label: option }),
    pick: (group, name) => group.getByRole('radio', { name, exact: true }).check(),
};

// A full page of the stock has three for each of its 50 packs.
const MOST_STOPS = 250;

// Goes forward with Tab until the target has the focus, and checks that the focus can be seen.
async function reach(target: Locator) {
    await expect(target).toBeVisible();
    await expect(target).toBeEnabled();
    const { keyboard } = target.page();
    const hasFocus = () => target.evaluate(element => element === document.activeElement);
    for (let stops = 0; !await hasFocus(); stops++) {
        expect(stops, `Tab does not reach ${target}`).toBeLessThan(MOST_STOPS);
        await keyboard.press('Tab');
    }
    const visible = await target.evaluate(element => {
        const { outlineStyle, outlineWidth } = getComputedStyle(element);
        return element.matches(':focus-visible') && outlineStyle !== 'none' && parseFloat(outlineWidth) >= 2;
    });
    expect(visible, `the focus on ${target} can be seen`).toBe(true);
    return keyboard;
}

export const keyboard: Hand = {
    press: async target => (await reach(target)).press('Enter'),
    tick: async box => {
        await (await reach(box)).press('Space');
        await expect(box).toBeChecked();
    },
    // Takes the place of what is there, as with the mouse.
    write: async (field, text) => {
        const keys = await reach(field);
        await keys.press('ControlOrMeta+A');
        await keys.type(text);
    },
    date: async (field, date) => {
        await (await reach(field)).type(date.split('-').reverse().join(''));
        await expect(field).toHaveValue(date);
    },
    choose: async (list, option) => {
        await (await reach(list)).type(option);
        await expect(list.locator('option:checked')).toHaveText(option);
    },
    // Tab stops once in a group where nothing is chosen yet, and the arrows choose.
    pick: async (group, name) => {
        const buttons = group.getByRole('radio');
        const keys = await reach(buttons.first());
        await keys.press('Space');
        const wanted = group.getByRole('radio', { name, exact: true });
        for (let at = 1; at < await buttons.count() && !await wanted.isChecked(); at++) {
            await keys.press('ArrowDown');
        }
        await expect(wanted).toBeChecked();
        await expect(wanted).toBeFocused();
    },
};
