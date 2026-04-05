/**
 * Extract Showdown data files (pokedex.ts, moves.ts) to JSON.
 * 
 * Usage:
 *   node scripts/extract_showdown_json.js
 * 
 * Outputs:
 *   scripts/_cache/pokedex.json
 *   scripts/_cache/moves.json
 *   scripts/_cache/gen{N}_pokedex.json  (for each gen override)
 *   scripts/_cache/gen{N}_moves.json
 */

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const SHOWDOWN = path.join(__dirname, '..', '..', 'repos', 'pokemon-showdown');
const CACHE = path.join(__dirname, '_cache');

if (!fs.existsSync(CACHE)) {
    fs.mkdirSync(CACHE, { recursive: true });
}

/**
 * Load a Showdown TS data file by evaluating it as JS.
 * Strips TypeScript types and function bodies that can't be eval'd.
 */
function loadTsData(filepath) {
    let raw = fs.readFileSync(filepath, 'utf-8');
    
    // Strip the "export const Name: Type =" prefix, keep just the object
    const match = raw.match(/export\s+const\s+(\w+).*?=\s*(\{[\s\S]*\})\s*;?\s*$/);
    if (!match) {
        console.error(`  Could not find export in ${filepath}`);
        return null;
    }
    
    let objLiteral = match[2];
    
    // Strip TypeScript type assertions and casts
    objLiteral = objLiteral.replace(/as\s+\w[\w.<>\[\]|&, ]*(?=[,}\n])/g, '');
    
    // Replace function bodies (callbacks like onHit, onBasePower, etc.) with null.
    // These are the main source of parse errors in moves.ts.
    // Pattern: key(args) { ... }, or key: function(args) { ... },
    objLiteral = stripFunctionBodies(objLiteral);

    // Evaluate in a sandbox
    const sandbox = {};
    try {
        vm.runInNewContext(`result = ${objLiteral}`, sandbox, {
            timeout: 60000,
            filename: path.basename(filepath),
        });
        return sandbox.result;
    } catch (e) {
        console.error(`  Error evaluating ${filepath}: ${e.message}`);
        // Try more aggressive stripping
        return loadTsDataFallback(filepath);
    }
}

/**
 * Strip function/method bodies from a JS object literal.
 * Replaces them with `null` so the rest can still be parsed.
 */
function stripFunctionBodies(text) {
    const result = [];
    let i = 0;
    const len = text.length;
    
    while (i < len) {
        // Detect method shorthand: identifier(...) {
        // or arrow function: (...) => {
        // or function expression: function(...) {
        const methodMatch = text.slice(i).match(
            /^(\w+)\s*\([^)]*\)\s*\{/
        );
        const arrowMatch = text.slice(i).match(
            /^(\([^)]*\)|[\w]+)\s*=>\s*\{/
        );
        const funcExprMatch = text.slice(i).match(
            /^function\s*\w*\s*\([^)]*\)\s*\{/
        );
        
        let matchLen = 0;
        let isMethod = false;
        
        if (methodMatch && !['if', 'for', 'while', 'switch', 'catch'].includes(methodMatch[1])) {
            matchLen = methodMatch[0].length;
            isMethod = true;
        } else if (funcExprMatch) {
            matchLen = funcExprMatch[0].length;
        }
        
        if (isMethod || funcExprMatch) {
            // Skip the opening brace we already matched
            let braceStart = i + matchLen - 1;
            let depth = 1;
            let j = braceStart + 1;
            
            // Find matching close brace
            while (j < len && depth > 0) {
                if (text[j] === '{') depth++;
                else if (text[j] === '}') depth--;
                // Skip string literals
                else if (text[j] === '"' || text[j] === "'" || text[j] === '`') {
                    const quote = text[j];
                    j++;
                    while (j < len && text[j] !== quote) {
                        if (text[j] === '\\') j++; // skip escaped char
                        j++;
                    }
                }
                j++;
            }
            
            // Replace entire method with null
            if (isMethod) {
                result.push(methodMatch[1] + ': null');
            } else {
                result.push('null');
            }
            i = j;
            continue;
        }
        
        // Handle arrow functions with block body: => { ... }
        if (arrowMatch) {
            let braceStart = i + arrowMatch[0].length - 1;
            let depth = 1;
            let j = braceStart + 1;
            while (j < len && depth > 0) {
                if (text[j] === '{') depth++;
                else if (text[j] === '}') depth--;
                else if (text[j] === '"' || text[j] === "'" || text[j] === '`') {
                    const quote = text[j];
                    j++;
                    while (j < len && text[j] !== quote) {
                        if (text[j] === '\\') j++;
                        j++;
                    }
                }
                j++;
            }
            result.push('null');
            i = j;
            continue;
        }
        
        // Skip string literals normally
        if (text[i] === '"' || text[i] === "'" || text[i] === '`') {
            const quote = text[i];
            result.push(text[i]);
            i++;
            while (i < len && text[i] !== quote) {
                if (text[i] === '\\') {
                    result.push(text[i]);
                    i++;
                }
                if (i < len) {
                    result.push(text[i]);
                    i++;
                }
            }
            if (i < len) {
                result.push(text[i]);
                i++;
            }
            continue;
        }
        
        result.push(text[i]);
        i++;
    }
    
    return result.join('');
}

/**
 * Fallback: extract only the simple data fields via regex.
 */
function loadTsDataFallback(filepath) {
    console.log(`    Using regex fallback for ${path.basename(filepath)}...`);
    const raw = fs.readFileSync(filepath, 'utf-8');
    const result = {};
    
    // Match entry blocks: identifier: { ... }  (tab-indented)
    const entryPattern = /^\t(\w[\w\d]*):\s*\{/gm;
    let entryMatch;
    
    while ((entryMatch = entryPattern.exec(raw)) !== null) {
        const key = entryMatch[1];
        const startIdx = entryMatch.index + entryMatch[0].length;
        
        // Find matching closing brace at same indent level
        let depth = 1;
        let j = startIdx;
        while (j < raw.length && depth > 0) {
            if (raw[j] === '{') depth++;
            else if (raw[j] === '}') depth--;
            else if (raw[j] === '"' || raw[j] === "'" || raw[j] === '`') {
                const q = raw[j]; j++;
                while (j < raw.length && raw[j] !== q) {
                    if (raw[j] === '\\') j++;
                    j++;
                }
            }
            j++;
        }
        
        const body = raw.substring(startIdx, j - 1);
        const entry = {};
        
        // Extract simple key: value pairs (skip functions)
        const lines = body.split('\n');
        for (const line of lines) {
            const trimmed = line.trim();
            // Simple: key: value,
            const kvMatch = trimmed.match(/^(\w+):\s*(.+?),?\s*$/);
            if (!kvMatch) continue;
            
            const k = kvMatch[1];
            let v = kvMatch[2].replace(/,$/, '').trim();
            
            // Skip function-like values
            if (v.includes('=>') || v.includes('function') || v.includes('(')) {
                if (k === 'drain' || k === 'recoil') {
                    // These are arrays like [1, 2]
                    try { entry[k] = JSON.parse(v.replace(/'/g, '"')); } catch(e) {}
                }
                continue;
            }
            
            // Parse value
            if (v === 'true') entry[k] = true;
            else if (v === 'false') entry[k] = false;
            else if (v === 'null') entry[k] = null;
            else if (v.match(/^-?\d+$/)) entry[k] = parseInt(v);
            else if (v.match(/^-?\d+\.\d+$/)) entry[k] = parseFloat(v);
            else if ((v.startsWith('"') && v.endsWith('"')) || (v.startsWith("'") && v.endsWith("'"))) {
                entry[k] = v.slice(1, -1);
            } else if (v.startsWith('[')) {
                try { entry[k] = JSON.parse(v.replace(/'/g, '"')); } catch(e) {}
            }
        }
        
        if (Object.keys(entry).length > 0) {
            result[key] = entry;
        }
    }
    
    return result;
}

// ── Extract base data ──────────────────────────────────────────────────────

console.log('Extracting Showdown data to JSON...\n');

// Pokedex
const pokedexPath = path.join(SHOWDOWN, 'data', 'pokedex.ts');
if (fs.existsSync(pokedexPath)) {
    console.log('  Parsing pokedex.ts...');
    const pokedex = loadTsData(pokedexPath);
    if (pokedex) {
        const outPath = path.join(CACHE, 'pokedex.json');
        fs.writeFileSync(outPath, JSON.stringify(pokedex, null, 2));
        console.log(`    -> ${Object.keys(pokedex).length} entries -> pokedex.json`);
    }
}

// Moves
const movesPath = path.join(SHOWDOWN, 'data', 'moves.ts');
if (fs.existsSync(movesPath)) {
    console.log('  Parsing moves.ts...');
    const moves = loadTsData(movesPath);
    if (moves) {
        const outPath = path.join(CACHE, 'moves.json');
        fs.writeFileSync(outPath, JSON.stringify(moves, null, 2));
        console.log(`    -> ${Object.keys(moves).length} entries -> moves.json`);
    }
}

// ── Extract gen-specific overrides ─────────────────────────────────────────

const GENS = [3, 4, 5];
const DATA_FILES = ['pokedex', 'moves'];

for (const gen of GENS) {
    for (const dataFile of DATA_FILES) {
        const modPath = path.join(SHOWDOWN, 'data', 'mods', `gen${gen}`, `${dataFile}.ts`);
        if (fs.existsSync(modPath)) {
            console.log(`  Parsing gen${gen}/${dataFile}.ts...`);
            const data = loadTsData(modPath);
            if (data) {
                const outPath = path.join(CACHE, `gen${gen}_${dataFile}.json`);
                fs.writeFileSync(outPath, JSON.stringify(data, null, 2));
                console.log(`    -> ${Object.keys(data).length} entries -> gen${gen}_${dataFile}.json`);
            }
        }
    }
}

console.log('\nDone! JSON files written to scripts/_cache/');
