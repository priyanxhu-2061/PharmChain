// A note or a reason: at most 500 characters, counted as the API does (Remark in
// backend/app/schemas/shipments.py). Returns what is wrong, or undefined.
export function remarkMistake(text: string, needed: boolean): string | undefined {
    const { length } = [...text.trim()];
    if (needed && !length) {
        return 'Write a reason.';
    }
    return length > 500 ? 'Write at most 500 characters.' : undefined;
}
