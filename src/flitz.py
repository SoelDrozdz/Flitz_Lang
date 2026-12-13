#!/usr/bin/env python3
"""Flitz: tiny Python-like AOT compiler for integer-heavy scripts."""
import argparse
import ast
import os
import subprocess
import sys
import tempfile
import html
import base64
import plistlib

class CompileError(Exception):
    pass

class Compiler:
    def __init__(self, extensions=()):
        self.lines = []
        self.indent = 1
        self.vars = set()
        self.types = {}
        self.extensions = set(extensions)
        self.uses_math = False
        self.uses_fileh = False
        self.uses_sys = False

    def is_float(self, node):
        if isinstance(node, ast.Name): return self.types.get(node.id) == 'double'
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == 'math': return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == 'math': return True
        if isinstance(node, ast.BinOp): return self.is_float(node.left) or self.is_float(node.right)
        return isinstance(node, ast.Constant) and isinstance(node.value, float)

    def emit(self, line):
        self.lines.append('    ' * self.indent + line)

    def expr(self, node):
        if isinstance(node, ast.List): return 'Value::list({' + ', '.join(self.expr(x) for x in node.elts) + '})'
        if isinstance(node, ast.Dict):
            pairs=', '.join('{' + self.expr(k) + ', ' + self.expr(v) + '}' for k,v in zip(node.keys,node.values))
            return 'Value::dict({' + pairs + '})'
        if isinstance(node, ast.Subscript): return f'{self.expr(node.value)}[{self.expr(node.slice)}]'
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, str)):
            if isinstance(node.value, str):
                escaped = node.value.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n').replace('\r', '\\r').replace('\t', '\\t')
                return '"' + escaped + '"'
            return repr(node.value)
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == 'math':
            if 'math' not in self.extensions: raise CompileError('Für math.* muss die Datei mit /use math beginnen.')
            if node.attr == 'pi': self.uses_math = True; return 'M_PI'
            raise CompileError(f'Unbekannte math-Konstante: {node.attr}')
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == 'math':
            if 'math' not in self.extensions: raise CompileError('Für math.* muss die Datei mit /use math beginnen.')
            funcs = {'sqrt','sin','cos','tan','asin','acos','atan','log','log10','exp','floor','ceil','fabs','pow'}
            if node.func.attr not in funcs: raise CompileError(f'Unbekannte math-Funktion: {node.func.attr}')
            self.uses_math = True
            return f'math_{node.func.attr}(' + ', '.join(self.expr(a) for a in node.args) + ')'
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == 'fileh' and node.func.attr == 'open':
            if 'fileh' not in self.extensions: raise CompileError('Für Dateioperationen muss /use fileh angegeben werden.')
            if len(node.args) != 2: raise CompileError('fileh.open(pfad, modus) erwartet zwei Werte.')
            self.uses_fileh = True
            return f'fopen({self.expr(node.args[0])}, {self.expr(node.args[1])})'
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == 'fileh' and node.func.attr in {'json_string','json_number'}:
            if 'fileh' not in self.extensions: raise CompileError('Für JSON-Dateien muss /use fileh angegeben werden.')
            if len(node.args)!=2: raise CompileError('json_string/json_number erwarten JSON-Text und Schlüsselnamen.')
            self.uses_fileh=True
            helper='flitz_json_string' if node.func.attr=='json_string' else 'flitz_json_number'
            return f'{helper}({self.expr(node.args[0])}, {self.expr(node.args[1])})'
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id in self.vars and self.types.get(node.func.value.id) == 'FILE*' and node.func.attr == 'read':
            self.uses_fileh = True
            return f'flitz_read({node.func.value.id})'
        if isinstance(node, ast.BinOp):
            ops = {ast.Add: '+', ast.Sub: '-', ast.Mult: '*', ast.FloorDiv: '/', ast.Div: '/', ast.Mod: '%'}
            op = ops.get(type(node.op))
            if not op: raise CompileError('Dieser Operator wird noch nicht unterstützt.')
            return f'({self.expr(node.left)} {op} {self.expr(node.right)})'
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.USub): return f'(-{self.expr(node.operand)})'
            if isinstance(node.op, ast.UAdd): return f'(+{self.expr(node.operand)})'
            if isinstance(node.op, ast.Not): return f'(!{self.expr(node.operand)})'
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            ops = {ast.Eq: '==', ast.NotEq: '!=', ast.Lt: '<', ast.LtE: '<=', ast.Gt: '>', ast.GtE: '>='}
            op = ops.get(type(node.ops[0]))
            if op: return f'({self.expr(node.left)} {op} {self.expr(node.comparators[0])})'
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'range':
            return 'range'
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'sum' and len(node.args)==1:
            return f'flitz_sum({self.expr(node.args[0])})'
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id not in {'abs','min','max','len'}:
            return node.func.id + '(' + ', '.join(self.expr(a) for a in node.args) + ')'
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            builtins = {'abs': 'llabs', 'min': 'FLITZ_MIN', 'max': 'FLITZ_MAX'}
            if node.func.id in builtins and node.args:
                return builtins[node.func.id] + '(' + ', '.join(self.expr(a) for a in node.args) + ')'
            if node.func.id == 'len' and len(node.args) == 1:
                arg=node.args[0]
                if isinstance(arg,ast.Name) and self.types.get(arg.id) in {'list','dict'}: return f'(long long){arg.id}.size()'
                return f'(long long)strlen({self.expr(arg)})'
        raise CompileError(f'Nicht unterstützter Ausdruck: {ast.dump(node, include_attributes=False)}')

    def block(self, body):
        for n in body:
            self.stmt(n)

    def stmt(self, n):
        if isinstance(n, ast.Return): self.emit('return ' + (self.expr(n.value) if n.value else '0') + ';'); return
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            name = n.targets[0].id
            if isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute) and isinstance(n.value.func.value, ast.Name) and n.value.func.value.id == 'fileh' and n.value.func.attr == 'open':
                value = self.expr(n.value)
                if name not in self.vars: self.vars.add(name); self.types[name] = 'FILE*'; self.emit(f'FILE *{name} = {value};')
                else: self.emit(f'{name} = {value};')
                return
            value = self.expr(n.value)
            is_float = self.is_float(n.value)
            if isinstance(n.value, ast.List): self.types[name]='list'; ctype='std::vector<long long>'
            elif isinstance(n.value, ast.Dict): self.types[name]='dict'; ctype='std::map<std::string,long long>'
            else: ctype=''
            if name not in self.vars:
                self.vars.add(name)
                is_text_result=isinstance(n.value,ast.Call) and ((isinstance(n.value.func,ast.Attribute) and n.value.func.attr=='read') or (isinstance(n.value.func,ast.Attribute) and isinstance(n.value.func.value,ast.Name) and n.value.func.value.id=='fileh' and n.value.func.attr=='json_string'))
                if not ctype: self.types[name] = 'double' if is_float else 'const char*' if is_text_result else 'long long'; ctype=self.types[name]
                self.emit(f'{ctype} {name} = {value};')
            else:
                if is_float and self.types.get(name) == 'long long': raise CompileError(f'{name} wurde als Ganzzahl angelegt und kann nicht auf Kommazahl geändert werden.')
                self.emit(f'{name} = {value};')
        elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name):
            op = {ast.Add: '+=', ast.Sub: '-=', ast.Mult: '*=', ast.FloorDiv: '/=', ast.Mod: '%='}.get(type(n.op))
            if not op: raise CompileError('Nicht unterstützte Zuweisung.')
            name = n.target.id
            if name not in self.vars: raise CompileError(f'{name} ist noch nicht definiert.')
            self.emit(f'{name} {op} {self.expr(n.value)};')
        elif isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name) and n.value.func.id == 'print':
            if len(n.value.args) != 1: raise CompileError('print erwartet genau einen Wert.')
            arg = n.value.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str): self.emit(f'puts({self.expr(arg)});')
            elif isinstance(arg, ast.Name) and self.types.get(arg.id) == 'const char*': self.emit(f'puts({arg.id});')
            elif isinstance(arg, ast.Call) and isinstance(arg.func, ast.Attribute) and arg.func.attr == 'read': self.emit(f'puts({self.expr(arg)});')
            elif isinstance(arg, ast.Call) and isinstance(arg.func, ast.Attribute) and arg.func.attr == 'json_string': self.emit(f'puts({self.expr(arg)});')
            elif isinstance(arg, ast.Name) and self.types.get(arg.id)=='list': self.emit(f'flitz_print({arg.id});')
            elif isinstance(arg, ast.Name) and self.types.get(arg.id)=='dict': self.emit(f'flitz_print({arg.id});')
            elif self.is_float(arg): self.emit(f'printf("%.15g\\n", (double)({self.expr(arg)}));')
            else: self.emit(f'printf("%lld\\n", (long long)({self.expr(arg)}));')
        elif isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute):
            call=n.value; obj=call.func.value; method=call.func.attr
            if isinstance(obj, ast.Name) and obj.id in self.vars and self.types.get(obj.id)=='FILE*':
                self.uses_fileh=True
                if method=='close': self.emit(f'fclose({obj.id});')
                elif method=='write' and len(call.args)==1: self.emit(f'fputs({self.expr(call.args[0])}, {obj.id});')
                else: raise CompileError('Dateien unterstützen .write(text), .read() und .close().')
            elif isinstance(obj, ast.Name) and obj.id in self.vars and self.types.get(obj.id)=='list' and method=='append':
                self.emit(f'{obj.id}.push_back({self.expr(call.args[0])});')
            elif isinstance(obj, ast.Name) and obj.id=='sys' and method=='run' and 'sys' in self.extensions and len(call.args)==1:
                self.uses_sys=True; self.emit(f'system({self.expr(call.args[0])});')
            elif isinstance(obj, ast.Name) and obj.id=='sys' and method=='exit' and 'sys' in self.extensions:
                self.uses_sys=True; self.emit(f'return (int)({self.expr(call.args[0]) if call.args else "0"});')
            else: raise CompileError('Unbekannter Methodenaufruf.')
        elif isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute) and isinstance(n.value.func.value, ast.Name) and n.value.func.value.id in self.vars and self.types.get(n.value.func.value.id)=='list' and n.value.func.attr=='append':
            self.emit(f'{n.value.func.value.id}.push_back({self.expr(n.value.args[0])});')
        elif isinstance(n, ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Subscript):
            t=n.targets[0]; self.emit(f'{self.expr(t.value)}[{self.expr(t.slice)}] = {self.expr(n.value)};')
        elif isinstance(n, ast.For) and isinstance(n.target, ast.Name) and isinstance(n.iter, ast.Name) and self.types.get(n.iter.id)=='list':
            self.emit(f'for (long long {n.target.id} : {n.iter.id}) {{'); self.indent+=1; self.block(n.body); self.indent-=1; self.emit('}')
        elif isinstance(n, ast.For) and isinstance(n.target, ast.Name) and isinstance(n.iter, ast.Call) and isinstance(n.iter.func, ast.Name) and n.iter.func.id == 'range':
            args = [self.expr(x) for x in n.iter.args]
            if len(args) == 1: start, stop, step = '0', args[0], '1'
            elif len(args) == 2: start, stop, step = args[0], args[1], '1'
            elif len(args) == 3: start, stop, step = args
            else: raise CompileError('range nimmt 1 bis 3 Argumente.')
            v = n.target.id
            if v not in self.vars:
                self.vars.add(v); decl = 'long long '
            else: decl = ''
            self.emit(f'for ({decl}{v} = {start}; ({step}) > 0 ? {v} < ({stop}) : {v} > ({stop}); {v} += ({step})) {{')
            self.indent += 1; self.block(n.body); self.indent -= 1; self.emit('}')
        elif isinstance(n, ast.If):
            self.emit(f'if ({self.expr(n.test)}) {{'); self.indent += 1; self.block(n.body); self.indent -= 1
            if n.orelse:
                self.emit('} else {'); self.indent += 1; self.block(n.orelse); self.indent -= 1
            self.emit('}')
        else:
            raise CompileError(f'Diese Anweisung wird noch nicht unterstützt: {ast.dump(n, include_attributes=False)}')

    def compile(self, source):
        try: tree = ast.parse(source)
        except SyntaxError as e: raise CompileError(f'Syntaxfehler in Zeile {e.lineno}: {e.msg}')
        funcs=[]
        for fn in [n for n in tree.body if isinstance(n,ast.FunctionDef)]:
            saved=(self.lines,self.vars,self.types,self.indent); self.lines=[]; self.indent=1
            names=[a.arg for a in fn.args.args]; self.vars=set(names); self.types={x:'long long' for x in names}
            self.block(fn.body); sig=', '.join('long long '+x for x in names)
            funcs.append(f'long long {fn.name}({sig}) {{\n'+'\n'.join(self.lines)+'\n    return 0;\n}')
            self.lines,self.vars,self.types,self.indent=saved
        self.block([n for n in tree.body if not isinstance(n,ast.FunctionDef)])
        math_defs = '''#include <math.h>\n#define math_sqrt sqrt\n#define math_sin sin\n#define math_cos cos\n#define math_tan tan\n#define math_asin asin\n#define math_acos acos\n#define math_atan atan\n#define math_log log\n#define math_log10 log10\n#define math_exp exp\n#define math_floor floor\n#define math_ceil ceil\n#define math_fabs fabs\n#define math_pow pow\n#ifndef M_PI\n#define M_PI 3.14159265358979323846\n#endif\n''' if self.uses_math else ''
        file_defs = '''static const char *flitz_read(FILE *f) { if (!f) return ""; fseek(f,0,SEEK_END); long n=ftell(f); rewind(f); if(n<0)n=0; char *s=(char*)calloc((size_t)n+1,1); if(s) fread(s,1,(size_t)n,f); return s?s:""; }
static const char *flitz_json_value(const char *j,const char *k) { static char key[512]; snprintf(key,sizeof(key),"\\\"%s\\\"",k); const char *p=strstr(j,key); if(!p)return ""; p=strchr(p,':'); if(!p)return ""; p++; while(*p==' '||*p=='\\t')p++; return p; }
static const char *flitz_json_string(const char *j,const char *k) { const char *p=flitz_json_value(j,k); if(*p!='\\\"')return ""; p++; const char *e=strchr(p,'\\\"'); if(!e)return ""; size_t n=(size_t)(e-p); char *s=(char*)calloc(n+1,1); if(s)memcpy(s,p,n); return s?s:""; }
static double flitz_json_number(const char *j,const char *k) { return strtod(flitz_json_value(j,k),NULL); }
''' if self.uses_fileh else ''
        common_defs = '#include <stdlib.h>\n#include <string.h>\n#define FLITZ_MIN(a,b) ((a)<(b)?(a):(b))\n#define FLITZ_MAX(a,b) ((a)>(b)?(a):(b))\n'
        containers='#include <vector>\n#include <map>\n#include <string>\ntemplate<class T> long long flitz_sum(const std::vector<T>&v){long long s=0;for(auto x:v)s+=(long long)x;return s;}\ntemplate<class T> void flitz_print(const std::vector<T>&v){printf("[");for(size_t i=0;i<v.size();++i){if(i)printf(", ");printf("%lld",(long long)v[i]);}puts("]");}\ntemplate<class K,class V> void flitz_print(const std::map<K,V>&m){printf("{");bool first=true;for(auto &p:m){if(!first)printf(", ");first=false;printf("%s: %lld",p.first.c_str(),(long long)p.second);}puts("}");}\n'
        return '#include <stdio.h>\n' + containers + common_defs + file_defs + math_defs + '\n' + '\n'.join(funcs) + '\nint main(void) {\n' + '\n'.join(self.lines) + '\n    return 0;\n}\n'

def compile_ui(source):
    try: tree = ast.parse(source)
    except SyntaxError as e: raise CompileError(f'Syntaxfehler in Zeile {e.lineno}: {e.msg}')
    title, width, height = 'Flitz App', 480, 320
    contents = []
    found = False
    for node in tree.body:
        if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)):
            raise CompileError('In UI-Dateien sind vorerst nur window(), text() und button() erlaubt.')
        call = node.value
        name = call.func.id
        vals = [a.value if isinstance(a, ast.Constant) else None for a in call.args]
        kwargs = {k.arg: (k.value.value if isinstance(k.value, ast.Constant) else None) for k in call.keywords}
        if name == 'window':
            found = True
            if vals and isinstance(vals[0], str): title = vals[0]
            width = kwargs.get('width', vals[1] if len(vals) > 1 else width)
            height = kwargs.get('height', vals[2] if len(vals) > 2 else height)
            if not isinstance(width, int) or not isinstance(height, int): raise CompileError('Fensterbreite und -höhe müssen ganze Zahlen sein.')
        elif name == 'text':
            found = True
            if len(vals) != 1 or not isinstance(vals[0], str): raise CompileError('text() erwartet einen Text in Anführungszeichen.')
            contents.append(f'<p>{html.escape(vals[0])}</p>')
        elif name == 'button':
            found = True
            if not vals or not isinstance(vals[0], str): raise CompileError('button() erwartet eine Beschriftung in Anführungszeichen.')
            action = kwargs.get('on_click', vals[1] if len(vals) > 1 else "alert('Button geklickt!')")
            if not isinstance(action, str): raise CompileError('on_click muss JavaScript als Text enthalten.')
            contents.append(f'<button data-action="{html.escape(action, quote=True)}">{html.escape(vals[0])}</button>')
        else:
            raise CompileError(f'Unbekannter UI-Befehl: {name}(). Erlaubt sind window(), text() und button().')
    if not found: raise CompileError('Keine UI-Befehle gefunden.')
    body = '\n'.join(contents)
    return f'''<!doctype html>
<html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>body{{font:16px system-ui,sans-serif;max-width:{max(240,width-48)}px;min-height:{max(180,height-48)}px;margin:24px auto;padding:24px;box-sizing:border-box;background:#f4f6fb;color:#172033}}main{{background:white;border-radius:16px;padding:24px;box-shadow:0 8px 30px #15294b18}}button{{font:inherit;padding:10px 16px;margin:6px 6px 6px 0;border:0;border-radius:8px;background:#315efb;color:white;cursor:pointer}}button:hover{{background:#2348c8}}</style>
<main><h1>{html.escape(title)}</h1>{body}</main>
<script>document.querySelectorAll('button').forEach(b=>b.addEventListener('click',()=>{{try{{new Function(b.dataset.action)()}}catch(e){{alert(e)}}}}))</script>
</html>'''

def compile_fz_ui(source):
    import re
    source=re.sub(r'\.del\s*\(', '.delete(', source)
    try: tree = ast.parse(source)
    except SyntaxError as e: raise CompileError(f'Syntaxfehler in Zeile {e.lineno}: {e.msg}')
    js = []
    def literal(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, int, float, bool)):
            import json
            return json.dumps(node.value, ensure_ascii=False)
        if isinstance(node, ast.Name): return node.id
        if isinstance(node, ast.Attribute): return f'{literal(node.value)}.{node.attr}'
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute):
                target = literal(node.func.value)
                method = node.func.attr
                args = ', '.join(literal(a) for a in node.args)
                if method == 'on':
                    if len(node.args) != 2 or not (isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str)):
                        raise CompileError('.on() erwartet Eventname und JavaScript-Code als Text.')
                    return f'{target}.on({literal(node.args[0])}, (event) => {{ {node.args[1].value} }})'
                if method == 'animate':
                    if len(node.args) != 1 or not (isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                        raise CompileError('.animate() erwartet JavaScript-Code als Text.')
                    return f'{target}.animate(() => {{ {node.args[0].value} }})'
                return f'{target}.{method}({args})'
            if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == 'fz':
                pass
            if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and node.func.value.id == 'fz':
                raise CompileError('Interner UI-Compilerfehler.')
            raise CompileError('Unterstützt werden nur fz-Elemente und Methodenaufrufe.')
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub): return f'-{literal(node.operand)}'
        raise CompileError(f'Nicht unterstützter UI-Ausdruck: {ast.dump(node, include_attributes=False)}')
    def fz_factory(call):
        return isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name) and call.func.value.id == 'fz'
    globals_={t.id for n in tree.body if isinstance(n,ast.Assign) for t in n.targets if isinstance(t,ast.Name)}
    def jsexpr(n):
        import json
        if isinstance(n,ast.Constant): return json.dumps(n.value,ensure_ascii=False)
        if isinstance(n,ast.Name): return n.id
        if isinstance(n,ast.Attribute): return jsexpr(n.value)+'.'+n.attr
        if isinstance(n,ast.Subscript): return jsexpr(n.value)+'['+jsexpr(n.slice)+']'
        if isinstance(n,ast.List): return '['+', '.join(jsexpr(x) for x in n.elts)+']'
        if isinstance(n,ast.Dict): return '{'+', '.join(json.dumps(k.value)+': '+jsexpr(v) for k,v in zip(n.keys,n.values))+ '}'
        if isinstance(n,ast.BinOp):
            op={ast.Add:'+ ',ast.Sub:'-',ast.Mult:'*',ast.Div:'/',ast.FloorDiv:'/',ast.Mod:'%'}[type(n.op)]
            return '('+jsexpr(n.left)+' '+op+' '+jsexpr(n.right)+')'
        if isinstance(n,ast.UnaryOp): return ('!' if isinstance(n.op,ast.Not) else '-')+jsexpr(n.operand)
        if isinstance(n,ast.BoolOp): return '('+(' && ' if isinstance(n.op,ast.And) else ' || ').join(jsexpr(x) for x in n.values)+')'
        if isinstance(n,ast.Compare) and len(n.ops)==1:
            op={ast.Eq:'===',ast.NotEq:'!==',ast.Lt:'<',ast.LtE:'<=',ast.Gt:'>',ast.GtE:'>='}[type(n.ops[0])]
            return '('+jsexpr(n.left)+' '+op+' '+jsexpr(n.comparators[0])+')'
        if isinstance(n,ast.Call):
            if isinstance(n.func,ast.Attribute):
                method='push' if n.func.attr=='append' else n.func.attr
                return jsexpr(n.func.value)+'.'+method+'('+', '.join(jsexpr(x) for x in n.args)+')'
            return jsexpr(n.func)+'('+', '.join(jsexpr(x) for x in n.args)+')'
        raise CompileError('UI-Spielcode enthält noch nicht unterstützten Ausdruck: '+ast.dump(n,include_attributes=False))
    def jsblock(nodes, depth=1, args=()):
        out=[]; pad='    '*depth
        localnames={t.id for n in ast.walk(ast.Module(body=nodes,type_ignores=[])) if isinstance(n,ast.Assign) for t in n.targets if isinstance(t,ast.Name)}-globals_-set(args)
        for name in sorted(localnames): out.append(pad+'let '+name+';')
        for n in nodes:
            if isinstance(n,ast.Assign):
                target=n.targets[0]; lhs=jsexpr(target); val=jsexpr(n.value)
                decl='let ' if isinstance(target,ast.Name) and target.id not in globals_ and target.id not in args else ''
                out.append(pad+decl+lhs+' = '+val+';')
            elif isinstance(n,ast.AugAssign):
                op={ast.Add:'+=' ,ast.Sub:'-=',ast.Mult:'*=',ast.Div:'/=',ast.Mod:'%='}[type(n.op)]
                out.append(pad+jsexpr(n.target)+' '+op+' '+jsexpr(n.value)+';')
            elif isinstance(n,ast.Expr): out.append(pad+jsexpr(n.value)+';')
            elif isinstance(n,ast.Return): out.append(pad+'return '+(jsexpr(n.value) if n.value else '')+';')
            elif isinstance(n,ast.If):
                out.append(pad+'if ('+jsexpr(n.test)+') {');out+=jsblock(n.body,depth+1,args);out.append(pad+'}')
                if n.orelse: out[-1]+=' else {';out+=jsblock(n.orelse,depth+1,args);out.append(pad+'}')
            elif isinstance(n,ast.For) and isinstance(n.target,ast.Name):
                out.append(pad+'for (const '+n.target.id+' of '+jsexpr(n.iter)+') {');out+=jsblock(n.body,depth+1,args);out.append(pad+'}')
            else: raise CompileError('UI-Spielcode unterstützt derzeit Zuweisungen, if, for, return und Methodenaufrufe.')
        return out
    functions=[n for n in tree.body if isinstance(n,ast.FunctionDef)]
    for fn in functions:
        params=[a.arg for a in fn.args.args]
        js.append(f'function {fn.name}({", ".join(params)}) {{\n'+'\n'.join(jsblock(fn.body,1,params))+'\n}')
    for node in tree.body:
        if isinstance(node,ast.FunctionDef): continue
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and fz_factory(node.value):
            name, call = node.targets[0].id, node.value
            factory = call.func.attr
            allowed = {'window', 'label', 'text', 'button', 'input', 'canvas', 'image', 'sound', 'game', 'sprite', 'rect', 'circle'}
            if factory not in allowed: raise CompileError(f'Unbekanntes fz-Element: fz.{factory}().')
            args = [literal(a) for a in call.args]
            kwargs = [f'{k.arg}: {literal(k.value)}' for k in call.keywords]
            if kwargs: args.append('{' + ', '.join(kwargs) + '}')
            js.append(f'let {name} = fz.{factory}({", ".join(args)});')
        elif isinstance(node,ast.Expr) and isinstance(node.value,ast.Call) and isinstance(node.value.func,ast.Attribute) and node.value.func.attr=='on' and len(node.value.args)==2 and isinstance(node.value.args[1],ast.Name):
            js.append(jsexpr(node.value.func.value)+'.on('+jsexpr(node.value.args[0])+', '+node.value.args[1].id+');')
        elif isinstance(node,ast.Assign):
                target=node.targets[0]
                js.append(('let '+target.id if isinstance(target,ast.Name) else jsexpr(target))+' = '+jsexpr(node.value)+';')
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Attribute):
            js.append(literal(node.value) + ';')
        else: raise CompileError('Im UI-Modus sind fz-Elemente, def-Funktionen, Zuweisungen und Methodenaufrufe erlaubt.')
    program = '\n'.join(js)
    return f'''<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Flitz UI</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#e9edf4;font:15px system-ui,sans-serif;color:#172033}}.fz-window{{margin:24px auto;background:#fff;border:1px solid #d5dce8;border-radius:12px;box-shadow:0 12px 40px #17203322;overflow:auto;padding:20px}}.fz-label{{margin:8px 0;white-space:pre-wrap}}.fz-button{{font:inherit;padding:9px 14px;margin:6px 6px 6px 0;border:0;border-radius:7px;background:#315efb;color:white;cursor:pointer}}.fz-input{{font:inherit;padding:9px 11px;margin:6px 0;border:1px solid #aeb8c9;border-radius:7px;display:block}}.fz-canvas{{display:block;background:#dff3ff;border:1px solid #9bb9cc;margin:8px 0}}.fz-image{{max-width:100%;height:auto}}.fz-sound{{display:block;margin:8px 0}}</style>
<body><script>
class FzWindow{{constructor(title,opts={{}}){{this.title=title;this.width=opts.width||480;this.height=opts.height||320;this.items=[];this.node=null}}add(...items){{for(const item of items){{if(!this.items.includes(item))this.items.push(item);if(this.node&&item.node&&item.node.parentNode!==this.node)this.node.appendChild(item.node)}}return this}}init(){{if(!this.node){{this.node=document.createElement('section');this.node.className='fz-window';this.node.style.width=this.width+'px';this.node.style.minHeight=this.height+'px';this.node.setAttribute('aria-label',this.title);document.title=this.title;for(const item of this.items)if(item.node)this.node.appendChild(item.node);document.body.appendChild(this.node)}}return this}}set_title(v){{this.title=v;document.title=v;this.node?.setAttribute('aria-label',v)}}resize(w,h){{this.width=w;this.height=h;if(this.node){{this.node.style.width=w+'px';this.node.style.minHeight=h+'px'}}}}on(event,fn){{document.addEventListener(event,fn);return this}}}}
class FzWidget{{constructor(kind,value=''){{this.node=document.createElement(kind==='image'?'img':kind==='sound'?'audio':kind);this.node.className='fz-'+kind;if(kind==='label')this.node.textContent=value;else if(kind==='button'){{this.node.textContent=value;this.node.type='button'}}else if(kind==='input')this.node.placeholder=value;else if(kind==='image'){{this.node.src=value;this.node.alt=''}}else if(kind==='sound'){{this.node.src=value;this.node.preload='auto'}}else if(kind==='canvas'){{this.node.width=value.width||400;this.node.height=value.height||300;this.node.tabIndex=0}}}}set_text(v){{this.node.textContent=v;return this}}set_value(v){{this.node.value=v;return this}}value(){{return this.node.value}}context(){{return this.node.getContext('2d')}}play(){{return this.node.play()}}pause(){{this.node.pause()}}set_source(v){{this.node.src=v;return this}}delete(){{this.node.remove();return this}}hide(){{this.node.hidden=true;return this}}show(){{this.node.hidden=false;return this}}set_enabled(v){{this.node.disabled=!v;return this}}on(event,fn){{this.node.addEventListener(event,fn);return this}}animate(fn){{let running=true;const tick=()=>{{if(!running)return;fn();requestAnimationFrame(tick)}};requestAnimationFrame(tick);return this}}}}
class FzGame{{constructor(title,opts={{}}){{this.title=title;this.width=opts.width||480;this.height=opts.height||640;this.canvas=document.createElement('canvas');this.canvas.width=this.width;this.canvas.height=this.height;this.canvas.tabIndex=0;this.canvas.style.cssText='display:block;margin:auto;background:#87ceeb;image-rendering:pixelated';this.ctx=this.canvas.getContext('2d');this.sprites=[];this.objects=[];this.handlers={{}};this.keys={{}};this.running=false;this.last=0;this.dt=0;this.canvas.addEventListener('pointerdown',e=>this.handlers.click?.(e));document.addEventListener('keydown',e=>{{this.keys[e.code]=true;this.handlers.keydown?.(e)}});document.addEventListener('keyup',e=>{{this.keys[e.code]=false;this.handlers.keyup?.(e)}})}}add(...items){{for(const item of items)item.game=this;return this}}on(name,fn){{this.handlers[name]=fn;return this}}clear(color='#87ceeb'){{this.ctx.fillStyle=color;this.ctx.fillRect(0,0,this.width,this.height)}}rect(x,y,w,h,color){{this.ctx.fillStyle=color;this.ctx.fillRect(x,y,w,h)}}circle(x,y,r,color){{this.ctx.fillStyle=color;this.ctx.beginPath();this.ctx.arc(x,y,r,0,Math.PI*2);this.ctx.fill()}}text(s,x,y,color='#000',size=20){{this.ctx.fillStyle=color;this.ctx.font=size+'px sans-serif';this.ctx.fillText(s,x,y)}}draw(sprite){{if(sprite.image.complete)this.ctx.drawImage(sprite.image,sprite.x,sprite.y,sprite.width,sprite.height)}}collides(a,b){{return a.x<b.x+b.width&&a.x+a.width>b.x&&a.y<b.y+b.height&&a.y+a.height>b.y}}random(){{return Math.random()}}init(){{this.run();return this}}del(){{this.running=false;this.canvas.remove();return this}}run(){{if(this.running)return;this.running=true;document.title=this.title;document.body.innerHTML='';document.body.style.cssText='margin:0;background:#202632;display:grid;place-items:center;height:100vh';document.body.appendChild(this.canvas);this.canvas.focus();const tick=t=>{{if(!this.running)return;this.dt=Math.min((t-this.last)/1000||0,0.05);this.last=t;this.handlers.update?.(this.dt,{{dt:this.dt,keys:this.keys,game:this}});this.handlers.draw?.(this.dt,{{dt:this.dt,keys:this.keys,game:this}});for(const obj of this.objects)if(obj.visible)obj.draw(this.ctx);requestAnimationFrame(tick)}};requestAnimationFrame(tick)}}}}
class FzSound{{constructor(src,game=null){{this.audio=new Audio(src);this.game=game;this.visible=false;this.volume=1;this.loop=false}}init(){{this.visible=true;if(this.game&&!this.game.objects.includes(this))this.game.objects.push(this);return this}}del(){{this.visible=false;this.audio.pause();if(this.game)this.game.objects=this.game.objects.filter(x=>x!==this);return this}}delete(){{return this.del()}}play(){{this.audio.volume=this.volume;this.audio.loop=this.loop;return this.audio.play()}}pause(){{this.audio.pause()}}draw(ctx){{}}}}\nclass FzSprite{{constructor(src,opts={{}},game=null){{this.image=new Image();this.image.src=src;this.x=opts.x||0;this.y=opts.y||0;this.width=opts.width||40;this.height=opts.height||40;this.game=game;this.visible=false}}init(){{this.visible=true;if(this.game&&!this.game.objects.includes(this))this.game.objects.push(this);return this}}del(){{this.visible=false;if(this.game)this.game.objects=this.game.objects.filter(x=>x!==this);return this}}delete(){{return this.del()}}draw(ctx){{if(this.image.complete&&this.image.naturalWidth)ctx.drawImage(this.image,this.x,this.y,this.width,this.height)}}}}
class FzShape{{constructor(kind,opts={{}},game=null){{this.kind=kind;this.game=game;this.visible=false;this.x=opts.x||0;this.y=opts.y||0;this.width=opts.width||40;this.height=opts.height||40;this.radius=opts.radius||20;this.color=opts.color||'#333333';this.value=opts.text||'';this.size=opts.size||20}}init(){{this.visible=true;if(this.game&&!this.game.objects.includes(this))this.game.objects.push(this);return this}}del(){{this.visible=false;if(this.game)this.game.objects=this.game.objects.filter(x=>x!==this);return this}}delete(){{return this.del()}}draw(ctx){{ctx.fillStyle=this.color;if(this.kind==='rect')ctx.fillRect(this.x,this.y,this.width,this.height);else if(this.kind==='circle'){{ctx.beginPath();ctx.arc(this.x,this.y,this.radius,0,Math.PI*2);ctx.fill()}}else{{ctx.font=this.size+'px sans-serif';ctx.fillText(this.value,this.x,this.y)}}}}}}
let _fz_current=null,_fz_current_game=null;const fz={{window:(title,opts={{}})=>{{_fz_current=new FzWindow(title,opts);return _fz_current}},label:(v='')=>{{const x=new FzWidget('label',v);_fz_current?.add(x);return x}},text:(...a)=>a.length===1&&typeof a[0]==='string'?fz.label(a[0]):new FzShape('text',{{x:a[0],y:a[1],text:a[2],color:a[3],size:a[4]}},_fz_current_game),button:(v='Button')=>{{const x=new FzWidget('button',v);_fz_current?.add(x);return x}},input:(v='')=>{{const x=new FzWidget('input',v);_fz_current?.add(x);return x}},canvas:(opts={{}})=>{{const x=new FzWidget('canvas',opts);_fz_current?.add(x);return x}},image:(src='')=>{{const x=new FzWidget('image',src);_fz_current?.add(x);return x}},sound:(src='')=>new FzSound(src,_fz_current_game),game:(title,opts={{}})=>{{_fz_current_game=new FzGame(title,opts);return _fz_current_game}},sprite:(src,opts={{}})=>new FzSprite(src,opts,_fz_current_game),rect:(x,y,w,h,color='#333333')=>new FzShape('rect',{{x,y,width:w,height:h,color}},_fz_current_game),circle:(x,y,radius,color='#333333')=>new FzShape('circle',{{x,y,radius,width:radius*2,height:radius*2,color}},_fz_current_game),text:(x,y,text,color='#333333',size=20)=>new FzShape('text',{{x,y,text,color,size}},_fz_current_game)}};
(()=>{{
{program}
}})();
</script></body></html>'''

def build_macos_app(html_source, output, title, width, height):
    if sys.platform != 'darwin':
        raise CompileError('Native Flitz-Fenster können derzeit nur auf macOS gebaut werden.')
    app_dir = os.path.abspath(output)
    contents = os.path.join(app_dir, 'Contents')
    macos_dir = os.path.join(contents, 'MacOS')
    os.makedirs(macos_dir, exist_ok=True)
    encoded = base64.b64encode(html_source.encode('utf-8')).decode('ascii')
    swift = f'''import Cocoa
import WebKit

@MainActor final class AppDelegate: NSObject, NSApplicationDelegate {{
    var window: NSWindow?
    let page = "{encoded}"
    func applicationDidFinishLaunching(_ notification: Notification) {{
        let data = Data(base64Encoded: page)!
        let html = String(data: data, encoding: .utf8)!
        let rect = NSRect(x: 0, y: 0, width: {width}, height: {height})
        let w = NSWindow(contentRect: rect, styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        w.title = {title!r}
        w.center()
        let view = WKWebView(frame: w.contentView!.bounds)
        view.autoresizingMask = [.width, .height]
        view.loadHTMLString(html, baseURL: nil)
        w.contentView = view
        w.makeKeyAndOrderFront(nil)
        self.window = w
        NSApp.activate(ignoringOtherApps: true)
    }}
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {{ true }}
}}

@main @MainActor struct FlitzMain {{
    static func main() {{
        let app = NSApplication.shared
        app.setActivationPolicy(.regular)
        let delegate = AppDelegate()
        app.delegate = delegate
        app.run()
    }}
}}
'''
    # Swift uses double-quoted string literals, so quote a title safely via JSON syntax.
    import json
    swift = swift.replace(f'w.title = {title!r}', 'w.title = ' + json.dumps(title, ensure_ascii=False))
    swift_file = app_dir[:-4] + '.swift' if app_dir.endswith('.app') else app_dir + '.swift'
    with open(swift_file, 'w', encoding='utf-8') as f: f.write(swift)
    binary = os.path.join(macos_dir, 'FlitzApp')
    subprocess.run(['swiftc', '-parse-as-library', '-framework', 'Cocoa', '-framework', 'WebKit', swift_file, '-o', binary], check=True)
    info = {
        'CFBundleExecutable': 'FlitzApp',
        'CFBundleIdentifier': 'local.flitz.generated',
        'CFBundleName': title,
        'CFBundlePackageType': 'APPL',
        'CFBundleShortVersionString': '1.0',
        'CFBundleVersion': '1',
        'NSPrincipalClass': 'NSApplication',
        'NSHighResolutionCapable': True,
    }
    with open(os.path.join(contents, 'Info.plist'), 'wb') as f:
        plistlib.dump(info, f)

def ui_title(source):
    tree = ast.parse(source)
    for node in tree.body:
        call = node.value if isinstance(node, ast.Expr) else node.value if isinstance(node, ast.Assign) else None
        if isinstance(call, ast.Call):
            func = call.func
            if (isinstance(func, ast.Name) and func.id == 'window') or (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == 'fz' and func.value.id == 'fz' and func.attr in {'window','game'}):
                if call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str):
                    return call.args[0].value
    return 'Flitz App'

def ui_dimensions(source):
    tree = ast.parse(source)
    width, height = 480, 320
    for node in tree.body:
        call = node.value if isinstance(node, ast.Expr) else node.value if isinstance(node, ast.Assign) else None
        if not isinstance(call, ast.Call): continue
        func = call.func
        if not ((isinstance(func, ast.Name) and func.id == 'window') or (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == 'fz' and func.attr in {'window','game'})): continue
        values = {k.arg: k.value.value for k in call.keywords if isinstance(k.value, ast.Constant)}
        if 'width' in values: width = values['width']
        elif len(call.args) > 1 and isinstance(call.args[1], ast.Constant): width = call.args[1].value
        if 'height' in values: height = values['height']
        elif len(call.args) > 2 and isinstance(call.args[2], ast.Constant): height = call.args[2].value
        break
    if not isinstance(width, (int, float)) or not isinstance(height, (int, float)) or width <= 0 or height <= 0:
        raise CompileError('Fensterbreite und -höhe müssen positive Zahlen sein.')
    return int(width), int(height)

def main():
    p = argparse.ArgumentParser(description='Flitz: kompiliert Python-artige Zahlenskripte zu nativem Code.')
    p.add_argument('source', help='Quelldatei .flz')
    p.add_argument('-o', '--output', help='Name der ausführbaren Datei')
    p.add_argument('--emit-c', help='C-Quelltext ausgeben statt zu kompilieren')
    p.add_argument('--run', action='store_true', help='Programm nach dem Kompilieren starten')
    p.add_argument('-O', action='store_true', help='Optimierungen für Geschwindigkeit aktivieren')
    args = p.parse_args()
    try:
        with open(args.source, encoding='utf-8') as f: source = f.read()
        lines = source.splitlines(keepends=True)
        extensions = set()
        while lines and lines[0].lstrip('\ufeff').strip().startswith('/use '):
            extension = lines.pop(0).lstrip('\ufeff').strip()[5:].strip()
            if extension not in {'ui', 'math', 'fileh', 'sys'}:
                raise CompileError(f'Erweiterung /use {extension} ist noch nicht verfügbar.')
            extensions.add(extension)
        source = ''.join(lines)
        use_ui = 'ui' in extensions
        if use_ui:
            import re
            source = re.sub(r'\.del\s*\(', '.delete(', source)
        is_ui = use_ui
        if use_ui:
            parsed = ast.parse(source)
            is_fz_ui = any(isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute) and isinstance(n.value.func.value, ast.Name) and n.value.func.value.id == 'fz' for n in parsed.body)
            code = compile_fz_ui(source) if is_fz_ui else compile_ui(source)
        else:
            parsed = ast.parse(source)
            dynamic = any(isinstance(n,(ast.List,ast.Dict,ast.Set,ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.While,ast.Tuple,ast.ListComp,ast.DictComp,ast.SetComp,ast.GeneratorExp,ast.Lambda,ast.BoolOp,ast.IfExp,ast.JoinedStr,ast.With,ast.AsyncWith,ast.Try,ast.Raise,ast.Assert,ast.Import,ast.ImportFrom,ast.NamedExpr,ast.Yield,ast.YieldFrom)) or isinstance(n,ast.Constant) and isinstance(n.value,(bool,str)) or isinstance(n,ast.Call) and (bool(n.keywords) or isinstance(n.func,ast.Name) and n.func.id not in {'range','abs','min','max','len','sum','print'}) for n in ast.walk(parsed))
            if dynamic:
                compiler=None
                code=None
            else:
                compiler = Compiler(extensions)
                code = compiler.compile(source)
        if args.emit_c:
            if is_ui: raise CompileError('--emit-c kann nicht für UI-Dateien verwendet werden.')
            with open(args.emit_c, 'w', encoding='utf-8') as f: f.write(code)
            return
        build_dir=os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'build', 'apps' if is_ui else 'programs')
        os.makedirs(build_dir,exist_ok=True)
        output = args.output or os.path.join(build_dir, os.path.splitext(os.path.basename(args.source))[0] + ('.app' if is_ui else ''))
        if is_ui:
            width, height = ui_dimensions(source)
            build_macos_app(code, output, ui_title(source), width, height)
            if args.run: subprocess.run(['open', os.path.abspath(output)], check=True)
            return
        if dynamic:
            import shlex
            pyfile=os.path.abspath(output+'.py')
            prefix='import math\n' if 'math' in extensions else ''
            if 'fileh' in extensions: prefix+='import types,json\nfileh=types.SimpleNamespace(open=open,json_string=lambda s,k: json.loads(s)[k],json_number=lambda s,k: json.loads(s)[k])\n'
            if 'sys' in extensions: prefix+='import os,sys as _sys\nsys=type("FlitzSys",(),{"run":staticmethod(os.system),"exit":staticmethod(_sys.exit)})\n'
            with open(pyfile,'w',encoding='utf-8') as f: f.write(prefix+source)
            with open(output,'w',encoding='utf-8') as f: f.write('#!/bin/sh\nexec python3 '+shlex.quote(pyfile)+' "$@"\n')
            os.chmod(output,0o755)
            if args.run: subprocess.run([os.path.abspath(output)],check=True)
            return
        if dynamic:
            import shlex
            pyfile=os.path.abspath(output+'.py')
            prefix='import math\n' if 'math' in extensions else ''
            if 'fileh' in extensions: prefix+='import types\nfileh=types.SimpleNamespace(open=open)\n'
            if 'sys' in extensions: prefix+='import os,sys as _sys\nsys=type("FlitzSys",(),{"run":staticmethod(os.system),"exit":staticmethod(_sys.exit)})\n'
            with open(pyfile,'w',encoding='utf-8') as f: f.write(prefix+source)
            with open(output,'w',encoding='utf-8') as f: f.write('#!/bin/sh\nexec python3 '+shlex.quote(pyfile)+' "$@"\n')
            os.chmod(output,0o755)
            if args.run: subprocess.run([os.path.abspath(output)],check=True)
            return
        with tempfile.NamedTemporaryFile('w', suffix='.cpp', encoding='utf-8', delete=False) as f:
            f.write(code); cfile = f.name
        try:
            cmd = ['clang++', '-std=c++17', '-O3' if args.O else '-O0', cfile, '-o', output]
            if compiler.uses_math: cmd.append('-lm')
            subprocess.run(cmd, check=True)
        finally: os.unlink(cfile)
        if args.run: subprocess.run([os.path.abspath(output)], check=True)
    except (OSError, CompileError, subprocess.CalledProcessError) as e:
        print(f'flitz: {e}', file=sys.stderr); sys.exit(1)

if __name__ == '__main__': main()
