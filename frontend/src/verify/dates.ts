import { TEXTS } from './texts';

const DAY = { day: 'numeric', month: 'short', year: 'numeric' } as const;

// A date without a time, such as 2028-01-31. In UTC, because the reader's time zone could move it by a day.
export const dayOf = (date: string) => new Intl.DateTimeFormat(TEXTS.locale, { ...DAY, timeZone: 'UTC' }).format(new Date(date));

// A moment, in the reader's own time.
export const momentOf = (time: string) =>
    new Intl.DateTimeFormat(TEXTS.locale, { ...DAY, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date(time));
