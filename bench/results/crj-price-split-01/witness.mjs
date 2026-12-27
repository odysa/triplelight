import { lottery } from './game.mjs'

const scalar = (_, x) => typeof x === 'bigint' ? String(x) : x
lottery(row => console.log(JSON.stringify(row, scalar)))
