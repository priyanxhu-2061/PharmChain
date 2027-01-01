// A report for evidence.py of what "node --test" ran: one JSON object in a line for each test. The
// reports of Node itself do not say which file a test is in.
export default async function* report(events) {
    for await (const { type, data } of events) {
        if (type === 'test:pass' || type === 'test:fail') {
            // Also "todo": such a test counts as passed for Node, whatever it did.
            const result = data.skip !== undefined || data.todo !== undefined ? 'skipped' : type === 'test:pass' ? 'passed' : 'failed';
            yield `${JSON.stringify({ file: data.file, name: data.name, result })}\n`;
        }
    }
}
