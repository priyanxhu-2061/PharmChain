// Every word that a buyer reads, so that a second language needs one more object of this form. The
// plain sentence in verify.html and the name in public/manifest.webmanifest are the only other texts.
import type { CameraProblem } from './useCamera';
import type { Problem, ResultCode } from './ask';

interface ResultText {
    title: string;
    advice: string;
    // About the first use of the code, only if its time is known.
    firstUse?: (time: string) => string;
}

const NOTHING_SAID = 'This says nothing about the medicine.';
const OTHER_WAY = "You can also scan the QR code with your phone's own camera app. It opens this page with the label.";

const RESULTS: Record<ResultCode, ResultText> = {
    NOT_REGISTERED: { title: 'Not registered', advice: 'We do not know this label. Do not use it. Ask the pharmacy.' },
    RECORD_MISMATCH: {
        title: 'Record does not match',
        advice: 'Our records of this pack do not agree with each other. Do not use it until it has been checked. Show this page to the pharmacy.',
    },
    RECALLED: { title: 'Recalled: do not use', advice: 'This batch has been called back. Return it to the pharmacy.' },
    TRY_LATER: { title: 'Too many wrong codes', advice: 'Wait one hour, then scan the pack again. Until then no code is accepted for it.' },
    WRONG_CODE: { title: 'Scratch code does not match', advice: 'Compare each letter and number with the label, and try again.' },
    NO_SALE: { title: 'No sale recorded', advice: 'Ask the pharmacy to record the sale, then check again. Your code is not used up.' },
    ALREADY_CHECKED: {
        title: 'You already checked this pack',
        advice: 'It passed on this device.',
        firstUse: time => `That was on ${time}.`,
    },
    ALREADY_USED: {
        title: 'Code already used: possible copy',
        advice: 'This is not proof of a copy: you or somebody else may have checked the pack before, with another phone or browser. Do not use it until the pharmacy has checked.',
        firstUse: time => `The code was first used on ${time}.`,
    },
    WAITING: { title: 'Not confirmed yet', advice: 'Keep this page open. Ask again in a few minutes. This is neither a pass nor a failure.' },
    PASSED: { title: 'Registered pack: checks passed', advice: 'The pack is registered, its sale is recorded, and its code was not used before.' },
};

const PROBLEMS: Record<Problem, string> = {
    NO_ANSWER: `There was no answer. Check your internet connection and try again. ${NOTHING_SAID}`,
    BUSY: `The check is busy. Please try again in a moment. ${NOTHING_SAID}`,
    BAD_CODE: 'The code was not accepted. It has 10 letters and numbers. Compare it with the label.',
    FAILED: `The check could not be finished. ${NOTHING_SAID} Try again. If it does not work, ask the pharmacy before you use the medicine.`,
};

const CAMERA: Record<CameraProblem, { title: string; advice: string }> = {
    NOT_SECURE: { title: 'The camera cannot be used here', advice: `This page was not opened over a secure connection, or this browser has no camera support. ${OTHER_WAY}` },
    REFUSED: { title: 'The camera is blocked', advice: `This page is not allowed to use the camera. Allow it in the settings of your browser, then try again. ${OTHER_WAY}` },
    MISSING: { title: 'No camera found', advice: `This device has no camera that the browser can use. ${OTHER_WAY}` },
    BUSY: { title: 'The camera is in use', advice: `Another app is using the camera. Close it, then try again. ${OTHER_WAY}` },
    OTHER: { title: 'The camera did not start', advice: `The camera could not be started. Try again. ${OTHER_WAY}` },
};

export const TEXTS = {
    // For dates.
    locale: 'en-GB',
    product: 'MediShield',
    start: {
        title: 'Check a medicine pack',
        scan: 'Scan QR code',
        steps: ['Scan the QR code on the label.', 'Enter the scratch code.', 'Read the result.'],
        noLabelTitle: 'This address has no complete label',
        noLabel: 'Scan the QR code on the pack.',
    },
    scanner: {
        title: 'Scan the QR code',
        hint: 'Hold the QR code of the label in front of the camera. If the browser asks, allow the camera.',
        video: 'Picture of the camera',
        notALabelTitle: 'This is not a MediShield label',
        notALabel: 'Look for another QR code on the pack. The camera is still on.',
        cameraAgain: 'Try the camera again',
        leave: 'Back',
    },
    camera: CAMERA,
    asking: { title: 'Checking the label', wait: 'Please wait.' },
    failed: { title: 'The check did not work', again: 'Try again' },
    pack: { batch: 'Batch', expiry: 'Expiry', maker: 'Made by', compare: 'Compare this with the pack in your hand. If it is another medicine, do not use it.' },
    code: {
        title: 'Enter the scratch code',
        label: 'Scratch code',
        hint: '10 letters and numbers from the label, for example ABCDE-23456.',
        check: 'Check this pack',
        checking: 'Checking',
        wait: 'This can take up to a minute. Keep this page open.',
        once: 'The code works once.',
        missing: 'Enter the code from the label.',
        wrongLetter: (letters: string[]) =>
            `A code never has ${letters.map(letter => `“${letter}”`).join(' and ')}. It has only letters and numbers, without 0, 1, I and O.`,
        wrongLength: (count: number) => `The code has 10 letters and numbers. You entered ${count}.`,
        notKeptTitle: 'This browser cannot remember this check',
        notKept: 'It does not let this page store anything. If you check this pack again later, you will read that its code was already used.',
    },
    results: RESULTS,
    problems: PROBLEMS,
    // The check without a connection.
    limited: {
        title: 'Limited check, not current',
        why: (time: string) => `MediShield did not answer. This page could only compare the label with a list that it stored earlier. The list is from ${time}.`,
        old: 'The stored list is old: more than 30 days. Any newer recalls are missing from it.',
        noPass: 'This is neither a pass nor a failure.',
        again: 'Try again',
        next: 'When you have a connection, try again for the full check. You will need the scratch code then.',
        unconfirmedTitle: 'Label not confirmed',
        unconfirmedAdvice: 'Ask the pharmacy before you use the medicine.',
        unconfirmed: 'This label could not be confirmed with the stored list. The manufacturer may be newer than the list, or something is wrong with the label.',
        signedTitle: 'Signed by a known manufacturer',
        signed: (maker: string) => `${maker} signed what this label says. A copied label looks the same: this check cannot notice a copy.`,
        inDateTitle: 'Expiry date not passed',
        inDate: {
            PHONE: (date: string) => `The label says ${date}. This was compared with the clock of this phone.`,
            LIST: (date: string) => `The label says ${date}. This was compared with the date of the stored list, because the clock of this phone is behind it.`,
        },
        expiredTitle: 'Expired: do not use',
        expired: {
            PHONE: (date: string) => `The label says ${date}. By the clock of this phone, that date has passed.`,
            LIST: (date: string) => `The label says ${date}. By the date of the stored list, that date has passed.`,
        },
        clockTitle: 'The clock of this phone seems wrong',
        clock: 'It is behind the date of the stored list. Check the date in the settings of the phone.',
        notListedTitle: 'Not on the stored recall list',
        notListed: (time: string) => `The list is from ${time}. A later recall, or one that is still being examined, is not on it.`,
        recalledTitle: RESULTS.RECALLED.title,
        recalled: (time: string) => `${RESULTS.RECALLED.advice} It is on the recall list of ${time}.`,
        noCodeTitle: 'Scratch code not checked',
        noCode: 'Whether the code was used before can only be checked with a connection.',
        noName: 'The name of the medicine cannot be shown without a connection. Compare the batch and the expiry date with the pack in your hand.',
    },
    result: {
        expiredTitle: 'Expired',
        expired: (date: string) => `The expiry date was ${date}. Do not use this medicine.`,
        expiredNoDate: 'The expiry date has passed. Do not use this medicine.',
        recallTitle: 'A recall of this batch is being examined',
        recall: 'It is not decided yet. Ask the pharmacy before you use this medicine.',
        // Never what exactly was seen: that would teach somebody who copies packs.
        unusualTitle: 'Unusual activity was seen for this pack',
        unusual: 'This does not prove that anything is wrong with it. Look whether the pack or its label was opened or changed, and ask the pharmacy before you use this medicine.',
        lost: 'We did not get an answer. Check your internet connection.',
        askAgain: 'Ask again',
        asking: 'Asking',
        checkAgain: 'Check again',
        enterAgain: 'Enter the code again',
        another: 'Check another pack',
        reference: 'Reference',
        referenceHint: 'The pharmacy can ask for this reference.',
        time: 'Checked',
        limit: 'This check is about the label. It cannot show what is inside the pack.',
    },
};
