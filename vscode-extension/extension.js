const vscode = require('vscode');
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');

function activate(context) {
  const output = vscode.window.createOutputChannel('Flitz');
  context.subscriptions.push(output);

  async function invoke(run) {
    const editor = vscode.window.activeTextEditor;
    if (!editor || editor.document.languageId !== 'flitz') {
      vscode.window.showErrorMessage('Öffne zuerst eine .flz-Datei.');
      return;
    }
    await editor.document.save();
    const file = editor.document.fileName;
    const folder = vscode.workspace.getWorkspaceFolder(editor.document.uri)?.uri.fsPath || path.dirname(file);
    const configured = vscode.workspace.getConfiguration('flitz').get('compilerPath', '').trim();
    const candidates = [configured, path.join(folder, 'src', 'flitz.py'), path.join(folder, 'flitz')].filter(Boolean);
    const compiler = candidates.find(p => fs.existsSync(p));
    if (!compiler) {
      vscode.window.showErrorMessage('Flitz-Compiler nicht gefunden. Öffne den Flitz-Projektordner oder setze flitz.compilerPath.');
      return;
    }
    const args = compiler.endsWith('.py') ? [compiler, file] : [file];
    if (!run && vscode.workspace.getConfiguration('flitz').get('optimize', true)) args.push('-O');
    if (run) args.push('--run');
    output.clear(); output.show(true);
    const child = spawn(compiler.endsWith('.py') ? 'python3' : compiler, args, { cwd: folder });
    child.stdout.on('data', data => output.append(data.toString()));
    child.stderr.on('data', data => output.append(data.toString()));
    child.on('error', err => vscode.window.showErrorMessage(`Flitz konnte nicht gestartet werden: ${err.message}`));
    child.on('close', code => output.appendLine(`\nFlitz beendet (Code ${code ?? 'unbekannt'}).`));
  }

  context.subscriptions.push(
    vscode.commands.registerCommand('flitz.compile', () => invoke(false)),
    vscode.commands.registerCommand('flitz.run', () => invoke(true))
  );
}
function deactivate() {}
module.exports = { activate, deactivate };
