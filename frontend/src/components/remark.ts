export const MOST = 500;
export const inWords = (number: number) => number.toLocaleString('en-GB');

// A note or a reason: at most 500 characters, or another limit, counted as the API does (Remark in
// backend/app/schemas/shipments.py). Returns what is wrong, or undefined.
export function remarkMistake(text: string, needed: boolean, most = MOST): string | undefined {
    const { length } = [...text.trim()];
    if (needed && !length) {
        return 'Write a reason.';
    }
    return length > most ? `Write at most ${inWords(most)} characters.` : undefined;
}
