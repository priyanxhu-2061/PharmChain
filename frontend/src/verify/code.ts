// The form of a scratch code, as in backend/app/core/codes.py. The server checks it again.
const ALPHABET = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ';
export const CODE_LENGTH = 10;

export const normalise = (typed: string) => typed.replace(/[ -]/g, '').toUpperCase();

// What a code can never hold, each once. By whole characters, not by halves of one.
export const wrongLetters = (code: string) => [...new Set(code)].filter(letter => !ALPHABET.includes(letter));
