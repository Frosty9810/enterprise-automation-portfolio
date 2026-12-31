import { tap } from 'node:test/reporters';
import { sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const fixture = new URL('./repair-example/', import.meta.url);
const fixturePath = fileURLToPath(fixture);

async function* relativeLocations(events) {
  for await (const event of events) {
    const file = event.data.file;
    if (event.type === 'test:fail' && typeof file === 'string' && file.startsWith(fixturePath)) {
      const relative = './' + file.slice(fixturePath.length).split(sep).join('/');
      yield { ...event, data: { ...event.data, file: relative } };
    } else {
      yield event;
    }
  }
}

export default async function* repairTap(events) {
  // TAP quotes native locations. Stack frames already use file URLs.
  for await (const chunk of tap(relativeLocations(events))) {
    yield chunk.replaceAll(fixture.href, './');
  }
}
