// What every page must keep to at every width: no sideways scroll, and the rules of WCAG 2 that axe
// can check by itself. A person still has to judge the rest.
import { AxeBuilder } from '@axe-core/playwright';
import type { Page } from '@playwright/test';

const WIDTHS = [375, 768, 1024, 1440];
// Below 1024 px the menu is a drawer, and below 640 px the lists look different.
const AXE_AT = [375, 1440];

// Gives a line for each fault, so that one run shows all of them. It names the rule and the place,
// never the content.
export async function faultsOf(page: Page, name: string, widths = WIDTHS): Promise<string[]> {
    const faults: string[] = [];
    const before = page.viewportSize()!;
    for (const width of widths) {
        await page.setViewportSize({ width, height: 900 });
        const tooWide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        if (tooWide > 0) {
            faults.push(`${name} at ${width} px: scrolls sideways by ${tooWide} px`);
        }
        if (AXE_AT.includes(width)) {
            const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
            faults.push(...violations.map(({ id, nodes }) => `${name} at ${width} px: ${id} at ${nodes.map(({ target }) => target.join(' ')).join(', ')}`));
        }
    }
    await page.setViewportSize(before);
    return faults;
}
