// Entry: Daria's app plus the feature modules. A feature registers itself on `hooks` when imported.
import { start } from './app.js';
// feature modules (one file each, see README)
import.meta.glob('./features/*.js', { eager: true });

start();
