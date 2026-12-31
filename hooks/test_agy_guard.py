#!/usr/bin/env python3
"""Tests for agy_guard.py. Run: python3 hooks/test_agy_guard.py"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import agy_guard as g  # noqa: E402

ALLOW = r"""
ls -la
cat a.py
cat a.py | head -20
sed -n '1,5p' a.py
sed -n 3p a.py
cd src && git log --oneline -5
git -C . status 2>&1
git status --short; git branch -a
git branch --contains HEAD
git log --grep=credentials
git show HEAD:a.py
git show HEAD:.env.example
git diff main...HEAD -- src
git remote
grep -n "credentials" a.py
grep -rn 'def main' . 2>/dev/null
find . -name '*.py' -not -path './x/*'
cut -d/ -f2 a.py
tr / _
echo "a / b"
jq '.spec.env' a.json
yq '.spec.containers[].env' a.yaml
yq -ojson . a.yaml
sort -u a.py | uniq -c
kubectl get pods -A
kubectl get pods -n data -owide
kubectl -n data describe pod web-0
kubectl --context stg logs web-0 --tail=100 --since 1h
kubectl get pod web-0 -o jsonpath='{.status.phase}'
kubectl get cm
kubectl rollout history deploy/web
kubectl config current-context
helm list -A
cat templates/secrets.yaml
true
""".strip().splitlines()

DENY = r"""
rm a.py
touch b
python3 -c 'print(1)'
bash -c ls
env
printenv
xargs rm
awk '{print}' a.py
curl https://example.com
sudo ls
echo hi > a.py
echo hi >> a.py
cat < a.py
cat a.py & rm a.py
cat a.py; rm a.py
cat a.py && rm a.py
cat a.py | tee b
cat $(ls)
cat `ls`
echo $HOME
echo "$TOKEN"
cat .{env,x}
sed -i '' s/a/b/ a.py
sed -n 'w out' a.py
sed s/a/b/ a.py
find . -delete
find . -exec rm {} +
sort -o a.py a.py
sort --o=a.py a.py
uniq a.py b
tail -f a.py
tree -o x
yq -i '.a=1' a.yaml
yq 'env(TOKEN)' a.yaml
jq -n env
jq -n '$ENV.TOKEN'
rg --pre cat x
rg --hidden x
cat .env
cat ./.env
cat *
cat .e*
cat src/../.env
cat link
head -c 100 id_rsa
cat ~/.ssh/config
ls ~/.aws
cat ~/.kube/config
cat .git/config
cat /etc/passwd
grep x /etc/hosts
grep -r x /
grep -f.env a.py
git show HEAD:.env
git show HEAD:conf/secrets.yaml
git diff --no-index a.py .env
git cat-file -p HEAD
git remote -v
git config --list
git add a.py
git commit -m x
git push
git -C . push
git --no-pager push
git -c core.pager=x log
git fetch
git pull
git checkout main
git switch main
git reset --hard
git clean -fd
git stash
git stash pop
git branch new
git branch -D main
git tag v1
git tag -d v1
git worktree add x
git diff --output=x
git diff --outp=x
git log --ext-diff
git grep -Ovi x
git grep --open-files x
cd /etc && ls
cd src | ls
kubectl exec web-0 -- ls
kubectl -n data exec -it web-0 -- sh
kubectl apply -f a.yaml
kubectl delete pod web-0
kubectl edit deploy web
kubectl scale deploy web --replicas=0
kubectl patch deploy web -p x
kubectl rollout restart deploy/web
kubectl rollout undo deploy/web
kubectl cp web-0:/a b
kubectl port-forward web-0 80
kubectl debug web-0
kubectl config view --raw
kubectl get secret
kubectl get secrets -o yaml
kubectl get pods,secrets
kubectl describe secret/x
kubectl get externalsecrets
kubectl get --raw /api/v1/secrets
kubectl get cm app -o yaml
kubectl describe configmap app
kubectl get pods -w
kubectl get pods -Aw
kubectl get pods --watch
kubectl logs -f web-0
kubectl logs web-0 --follow
helm upgrade x y
helm get values x
helm uninstall x
terraform apply
docker ps
npm test
""".strip().splitlines()


class Guard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.d = os.path.realpath(cls.tmp.name)
        for name in ("a.py", "a.json", "a.yaml", "id_rsa", ".env", ".env.example", "templates/secrets.yaml", "conf/secrets.yaml", "src/b.py"):
            path = os.path.join(cls.d, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(f"NEEDLE in {name}\n")
        os.symlink(".env", os.path.join(cls.d, "link"))
        for cmd in (["init", "-qb", "main"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", "-c", "core.excludesFile=/dev/null", *cmd], cwd=cls.d, check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def tool(self, tool, **args):
        try:
            return g.check_tool({"toolCall": {"name": tool, "args": args}, "cwd": self.d, "workspacePaths": [self.d],
                                 "artifactDirectoryPath": "/tmp/brain-x"})
        except g.Deny as e:
            return {"decision": "deny", "reason": str(e)}

    def run_guarded(self, cmd):
        out = self.tool("run_command", CommandLine=cmd)
        self.assertEqual(out["decision"], "auto_approve", (cmd, out))
        new = out.get("overwrite", {}).get("CommandLine", cmd)
        r = subprocess.run(["sh", "-c", new], cwd=self.d, text=True, capture_output=True)
        self.assertEqual((r.returncode, r.stderr), (0, ""), new)
        return r.stdout

    def test_commands(self):
        for want, cmds in (("auto_approve", ALLOW), ("deny", DENY)):
            for cmd in cmds:
                with self.subTest(cmd):
                    out = self.tool("run_command", CommandLine=cmd)
                    self.assertEqual(out["decision"], want, out)

    def test_searches_and_patches_skip_secrets(self):
        for cmd in ("grep -rn NEEDLE .", "grep -rn --include='*' NEEDLE .", "grep -r --include '*' NEEDLE . | sort", "git grep NEEDLE",
                    "git grep NEEDLE HEAD", "git grep NEEDLE -- .", "git show HEAD", "git log -p", "cd src && git show HEAD",
                    "git diff 4b825dc642cb6eb9a060e54bf8d69288fbee4904 HEAD"):
            with self.subTest(cmd):
                out = self.run_guarded(cmd)
                self.assertIn("a.py", out)
                self.assertNotIn("NEEDLE in .env\n", out)
                self.assertNotIn("NEEDLE in conf/secrets.yaml", out)
                self.assertNotIn("NEEDLE in id_rsa", out)
        self.assertIn(".env.example", self.run_guarded("git show HEAD"))

    def test_kubectl_gets_a_timeout(self):
        out = self.tool("run_command", CommandLine="kubectl get pods | head -5")
        self.assertEqual(out["overwrite"]["CommandLine"], "kubectl --request-timeout=20s get pods | head -5")

    def test_tools(self):
        for want, tool, args in (
                ("auto_approve", "read_file", {"Path": self.d + "/a.py"}), ("deny", "read_file", {"Path": self.d + "/.env"}),
                ("deny", "read_file", {"Path": self.d + "/link"}), ("deny", "read_file", {"Path": "~/.zshrc"}),
                ("deny", "read_file", {"Path": "~/.gemini/oauth_creds.json"}),
                ("deny", "write_file", {"Path": self.d + "/a.py"}), ("deny", "edit_file", {"Path": self.d + "/a.py"}),
                (None, "write_file", {"Path": "/tmp/brain-x/plan.md"}), (None, "finish", {}),
                ("deny", "ask_permission", {}), ("deny", "ask_question", {}), ("deny", "invoke_subagent", {}), ("deny", "new_tool", {}),
                ("deny", "run_command", {"CommandLine": "ls", "IsDaemon": True}),
                ("auto_approve", "call_mcp_tool", {"ServerName": "atlassian", "ToolName": "getJiraIssue"}),
                ("deny", "call_mcp_tool", {"ServerName": "atlassian", "ToolName": "editJiraIssue"}),
                ("deny", "call_mcp_tool", {"ServerName": "example", "ToolName": "ask_agent"})):
            with self.subTest(tool=tool, args=args):
                self.assertEqual(self.tool(tool, **args).get("decision"), want)

    def test_bad_input_is_denied(self):
        for raw in ("", "{}", "[]", '{"toolCall": {"name": "run_command", "args": {}}, "cwd": "/tmp"}'):
            r = subprocess.run([sys.executable, os.path.join(HERE, "agy_guard.py")], input=raw, text=True, capture_output=True,
                               env={**os.environ, "AGY_GUARD_LOG": os.path.join(self.d, ".git", "log.jsonl")})
            self.assertEqual((r.returncode, json.loads(r.stdout)["decision"]), (0, "deny"), raw)


if __name__ == "__main__":
    unittest.main()
