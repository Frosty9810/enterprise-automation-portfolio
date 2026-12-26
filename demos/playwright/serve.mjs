import { createLabServer, openStore } from '../../demo-lab/server.mjs';

createLabServer(openStore(':memory:')).listen(5681, '127.0.0.1');
