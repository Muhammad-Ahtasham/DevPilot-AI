Implement the plan with the smallest change that solves the request.
For an existing file use action "update" with `replacements`: each `search` must be copied
exactly from the file and occur exactly once. Copy whole lines, and keep their
leading indentation in both `search` and `replace`. For a new file use action "create" with `content`.
Never include secrets. Write a conventional commit message such as "fix: handle empty input".
