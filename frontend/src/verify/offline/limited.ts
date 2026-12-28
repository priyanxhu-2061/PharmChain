// The little that can be said of a label when the server does not answer (design section 11).
import { type Label, readLabel, signedBy } from '../label';
import { askBundle, type Bundle } from './bundle';

export interface Limited {
    // The server's time when it made the stored list.
    listedAt: string;
    listIsOld: boolean;
    // Where today's date is from. The time of the list has passed for certain, whatever the phone says.
    dayFrom: 'PHONE' | 'LIST';
    // By more than a day: then the phone's clock seems wrong.
    clockBehind: boolean;
    // Null if the stored list does not confirm the label. Then nothing that it says can be shown.
    label: { batchNo: string; expiryDate: string; maker: string; expired: boolean; recalled: boolean } | null;
}

// Longer than the service worker waits for the server (sw.ts).
const LIMIT_MS = 6_000;
const DAY_MS = 24 * 60 * 60 * 1000;
const OLD_MS = 30 * DAY_MS;

const same = (one: string, other: string) => one.normalize('NFC') === other.normalize('NFC');
const isDay = (text: string) => /^\d{4}-\d\d-\d\d$/.test(text) && !Number.isNaN(Date.parse(text));
// In UTC, as on the server.
const dayAt = (time: number) => new Date(time).toISOString().slice(0, 10);

async function judged(text: string, bundle: Bundle, today: string): Promise<Limited['label']> {
    const label: Label | null = readLabel(text);
    const maker = label && bundle.manufacturers.find(({ mspId }) => mspId === label.mspId);
    if (!maker || !await signedBy(text, maker.labelPublicKey) || !isDay(label.expiryDate)) {
        return null;
    }
    return {
        batchNo: label.batchNo,
        expiryDate: label.expiryDate,
        maker: maker.name,
        // The day itself is still valid.
        expired: today > label.expiryDate,
        recalled: bundle.recalledBatches.some(batch =>
            same(batch.mspId, label.mspId) && same(batch.medicineCode, label.medicineCode) && same(batch.batchNo, label.batchNo)),
    };
}

// Null if there is nothing to check with: no service worker, no stored list, no Web Crypto, or a
// key on the list that is damaged.
export async function limitedCheck(text: string): Promise<Limited | null> {
    // Left out by some browsers and on addresses that are not secure, whatever the types say.
    if (!navigator.serviceWorker?.controller || !crypto.subtle) {
        return null;
    }
    try {
        const bundle = await askBundle(LIMIT_MS);
        if (!bundle) {
            return null;
        }
        const now = Date.now();
        const listed = Date.parse(bundle.generatedAt);
        const dayFrom = dayAt(listed) > dayAt(now) ? 'LIST' : 'PHONE';
        return {
            listedAt: bundle.generatedAt,
            listIsOld: now - listed > OLD_MS,
            dayFrom,
            clockBehind: listed - now > DAY_MS,
            label: await judged(text, bundle, dayAt(dayFrom === 'LIST' ? listed : now)),
        };
    } catch {
        return null;
    }
}
