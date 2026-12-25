import { report } from './register.mjs';

try {
  process.stdout.write(report());
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
