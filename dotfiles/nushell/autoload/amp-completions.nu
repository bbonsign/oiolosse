# Nushell completions for the Amp CLI (https://ampcode.com).
#
# Amp ships its own completion engine: `amp completions fish` prints a script
# that embeds the full command tree (subcommands, aliases, flags, flag choices)
# and asks `amp` to complete each word. This completer runs that script through
# fish, so it covers every subcommand and stays current as Amp updates. The
# script is cached and regenerated whenever the amp binary changes.

const amp_fish_cache = ($nu.cache-dir | path join amp-completions.fish)

def "nu-complete amp script" [] {
  # `which` would also list the extern below, so search PATH for the binary.
  let amp = (
    $env.PATH | split row (char esep)
    | each {|dir| $dir | path join amp }
    | where ($it | path exists)
    | get 0?
  )
  if $amp == null { return null }
  let built = (ls ($amp | path expand) | get 0.modified)
  let stale = not ($amp_fish_cache | path exists) or (ls $amp_fish_cache | get 0.modified) < $built
  if $stale {
    mkdir ($amp_fish_cache | path dirname)
    ^$amp completions fish | save --force $amp_fish_cache
  }
  $amp_fish_cache
}

def "nu-complete amp thread-ids" [] {
  ^amp threads list --json --limit 50
  | from json
  | each {|t| {value: $t.id description: $t.title} }
}

# Subcommands of `amp threads` whose first argument is a thread ID.
const amp_thread_commands = [
  continue c usage context analyze-context color label share s rename r
  archive delete markdown md export raw raw-thread fork f
]

# Commands that work but that Amp hides from its completion engine.
const amp_hidden_commands = [
  {parent: [] value: sync description: "Mirror live working-tree changes from the Orb to your local checkout"}
  {parent: [threads] value: fork description: "Fork an existing thread"}
]

def "nu-complete amp" [token: record, place: record] {
  let words = ($place.command | skip 1)
  let args = (
    $words | drop 1 | where not ($it starts-with -)
    | each {|w| if $w in [t thread] { "threads" } else { $w } }
  )
  let is_thread_arg = not ($token.text starts-with -) and (
    $args == [sync]
    or (($args | length) == 2 and $args.0 == threads and $args.1 in $amp_thread_commands)
  )
  if $is_thread_arg {
    return (nu-complete amp thread-ids | where value starts-with $token.text)
  }

  let script = (nu-complete amp script)
  if $script == null { return null }

  # When the engine answers "complete a path here", report it on stderr, which
  # fish does not filter, so Nushell can use its own file completion instead.
  # The word being completed stays unquoted so an empty one stays empty.
  let fish = 'source $argv[1]
    function __fish_complete_path; echo files >&2; end
    complete -C (string join " " -- (string escape -- $argv[2..-2]) $argv[-1])'
  let result = (^fish --no-config -c $fish $script amp ...$words | complete)
  let hidden = (
    $amp_hidden_commands
    | where {|c| $c.parent == $args and ($c.value starts-with $token.text) }
    | select value description
  )

  if ($result.stderr | str trim) == files and ($hidden | is-empty) {
    return null
  }

  $result.stdout | lines | each {|line|
    let parts = ($line | split row "\t")
    {value: $parts.0 description: ($parts.1? | default "")}
  }
  | append $hidden
}

@complete "nu-complete amp"
export extern amp [...args]
