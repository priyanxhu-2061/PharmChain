const two = (number: number) => String(number).padStart(2, '0');

// A moment in the time zone of this computer, written like the dates: 2026-12-24 14:05.
export function When({ at }: { at: string }) {
    const time = new Date(at);
    return (
        <time dateTime={at} className="whitespace-nowrap">
            {`${time.getFullYear()}-${two(time.getMonth() + 1)}-${two(time.getDate())} ${two(time.getHours())}:${two(time.getMinutes())}`}
        </time>
    );
}
