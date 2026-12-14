CREATE TABLE accounts (
	id INTEGER NOT NULL, 
	name VARCHAR(64) NOT NULL, 
	display_name VARCHAR(80) NOT NULL, 
	whats_new_seen VARCHAR(32) NOT NULL, 
	role VARCHAR(16) NOT NULL, 
	sign_in VARCHAR(16) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	password_changed_at DATETIME, 
	email VARCHAR(255) NOT NULL, 
	email_source VARCHAR(16) DEFAULT '' NOT NULL, 
	email_confirmed BOOLEAN DEFAULT 1 NOT NULL, 
	email_proven BOOLEAN DEFAULT 0 NOT NULL, 
	provider_email VARCHAR(255) DEFAULT '' NOT NULL, 
	provider_email_off VARCHAR(255) DEFAULT '' NOT NULL, 
	provider_email_from VARCHAR(80) DEFAULT '' NOT NULL, 
	language VARCHAR(16) NOT NULL, 
	browser_language VARCHAR(16) NOT NULL, 
	created_at DATETIME NOT NULL, 
	last_seen_at DATETIME, 
	failed_logins INTEGER NOT NULL, 
	locked_until DATETIME, 
	blocked_at DATETIME, 
	deleted_at DATETIME, 
	password_reset_notice BOOLEAN DEFAULT 0 NOT NULL, 
	totp_secret_enc TEXT NOT NULL, 
	totp_recovery TEXT NOT NULL, 
	totp_last_step INTEGER NOT NULL, 
	totp_pending TEXT DEFAULT '' NOT NULL, 
	totp_pending_until DATETIME, 
	avatar BLOB, 
	avatar_at DATETIME, 
	avatar_source VARCHAR(16) DEFAULT '' NOT NULL, 
	passkey_handle VARCHAR(64) DEFAULT '' NOT NULL, 
	new_sign_in_mail BOOLEAN DEFAULT 1 NOT NULL, 
	new_password_origin VARCHAR(16) DEFAULT '' NOT NULL, 
	preferences JSON, 
	theme VARCHAR(16) DEFAULT '' NOT NULL, 
	device_key VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
);
CREATE TABLE api_keys (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	account_id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	"right" VARCHAR(16) NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	prefix VARCHAR(16) NOT NULL, 
	created_at DATETIME NOT NULL, 
	last_used_at DATETIME, 
	expires_at DATETIME, 
	blocked_at DATETIME, 
	client_id VARCHAR(64), 
	refresh_hash VARCHAR(64), 
	signed_in_at DATETIME, 
	refreshed_at DATETIME, 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	UNIQUE (token_hash)
);
CREATE TABLE api_tokens (
	id INTEGER NOT NULL, 
	account_id INTEGER NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	level VARCHAR(8) NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	prefix VARCHAR(16) NOT NULL, 
	created_at DATETIME NOT NULL, 
	last_used_at DATETIME, 
	expires_at DATETIME, 
	blocked_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	UNIQUE (token_hash)
);
CREATE TABLE auth_sessions (
	id INTEGER NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	account_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	expires_at DATETIME NOT NULL, 
	last_seen_at DATETIME NOT NULL, 
	ip VARCHAR(64) NOT NULL, 
	user_agent VARCHAR(255) NOT NULL, 
	provider_checked BOOLEAN DEFAULT 0 NOT NULL, 
	uid VARCHAR(32), 
	remember BOOLEAN DEFAULT 1 NOT NULL, 
	stage VARCHAR(8) DEFAULT 'full' NOT NULL, 
	kind VARCHAR(8) DEFAULT 'browser' NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (token_hash), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE check_days (
	day VARCHAR(10) NOT NULL, 
	checks INTEGER NOT NULL, 
	errors INTEGER NOT NULL, 
	PRIMARY KEY (day)
);
CREATE TABLE email_changes (
	id INTEGER NOT NULL, 
	account_id INTEGER NOT NULL, 
	address VARCHAR(255) NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	expires_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (account_id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	UNIQUE (token_hash)
);
CREATE TABLE entries (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	list_id INTEGER NOT NULL, 
	url TEXT NOT NULL, 
	url_key TEXT NOT NULL, 
	host VARCHAR(255) NOT NULL, 
	page_title TEXT DEFAULT '' NOT NULL, 
	description TEXT DEFAULT '' NOT NULL, 
	image_url TEXT DEFAULT '' NOT NULL, 
	load_mode VARCHAR(8) DEFAULT '' NOT NULL, 
	always_browser BOOLEAN DEFAULT 0 NOT NULL, 
	keep VARCHAR(8), 
	archive_state VARCHAR(16) DEFAULT 'pending' NOT NULL, 
	archive_error VARCHAR(32) DEFAULT '' NOT NULL, 
	archive_due_at DATETIME, 
	archive_tries INTEGER DEFAULT '0' NOT NULL, 
	preview_at DATETIME, 
	position FLOAT DEFAULT '0' NOT NULL, 
	trash_place VARCHAR(48) DEFAULT '' NOT NULL, 
	preview_own BOOLEAN DEFAULT 0 NOT NULL, 
	running_since DATETIME, 
	running_browser BOOLEAN DEFAULT 0 NOT NULL, 
	own_title TEXT, 
	note TEXT DEFAULT '' NOT NULL, 
	color VARCHAR(16) DEFAULT '' NOT NULL, 
	symbol VARCHAR(32) DEFAULT '' NOT NULL, 
	note_by INTEGER, 
	fetch_state VARCHAR(16) DEFAULT 'pending' NOT NULL, 
	fetch_tries INTEGER DEFAULT '0' NOT NULL, 
	next_fetch_at DATETIME, 
	fetched_at DATETIME, 
	follows_default BOOLEAN DEFAULT 1 NOT NULL, 
	price FLOAT, 
	price_text VARCHAR(64) DEFAULT '' NOT NULL, 
	votes INTEGER, 
	dead BOOLEAN DEFAULT 0 NOT NULL, 
	tracks_reads BOOLEAN DEFAULT 0 NOT NULL, 
	alive_due_at DATETIME, 
	alive_checked_at DATETIME, 
	fail_count INTEGER DEFAULT '0' NOT NULL, 
	fail_first_at DATETIME, 
	fail_last_at DATETIME, 
	fail_reason VARCHAR(32) DEFAULT '' NOT NULL, 
	dead_since DATETIME, 
	dead_reason VARCHAR(32) DEFAULT '' NOT NULL, 
	back_at DATETIME, 
	back_after INTEGER, 
	back_changed BOOLEAN, 
	redirect_to TEXT DEFAULT '' NOT NULL, 
	alive_blocked INTEGER, 
	last_change TEXT DEFAULT '' NOT NULL, 
	last_change_at DATETIME, 
	last_sentence JSON, 
	added_by INTEGER, 
	import_quiet BOOLEAN DEFAULT 0 NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	deleted_at DATETIME, 
	deleted_by INTEGER, 
	added_via JSON, 
	changed_via JSON, 
	deleted_via JSON, 
	search_text TEXT DEFAULT '' NOT NULL, 
	title_sort TEXT DEFAULT '' NOT NULL, 
	FOREIGN KEY(list_id) REFERENCES lists (id) ON DELETE CASCADE, 
	FOREIGN KEY(note_by) REFERENCES accounts (id) ON DELETE SET NULL, 
	FOREIGN KEY(added_by) REFERENCES accounts (id) ON DELETE SET NULL, 
	FOREIGN KEY(deleted_by) REFERENCES accounts (id) ON DELETE SET NULL
);
CREATE TABLE entry_comments (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	entry_id INTEGER NOT NULL, 
	author_id INTEGER, 
	text TEXT NOT NULL, 
	search_text TEXT DEFAULT '' NOT NULL, 
	created_at DATETIME NOT NULL, 
	edited_at DATETIME, 
	FOREIGN KEY(entry_id) REFERENCES entries (id) ON DELETE CASCADE, 
	FOREIGN KEY(author_id) REFERENCES accounts (id) ON DELETE SET NULL
);
CREATE TABLE entry_guest_links (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	entry_id INTEGER NOT NULL, 
	owner_id INTEGER NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	sealed VARCHAR(400) NOT NULL, 
	since DATETIME NOT NULL, 
	expires_at DATETIME, 
	expires_on VARCHAR(10) DEFAULT '' NOT NULL, 
	by_id INTEGER, 
	password_hash VARCHAR(400) DEFAULT '' NOT NULL, 
	options JSON NOT NULL, 
	UNIQUE (entry_id), 
	FOREIGN KEY(entry_id) REFERENCES entries (id) ON DELETE CASCADE, 
	FOREIGN KEY(owner_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	UNIQUE (token_hash), 
	FOREIGN KEY(by_id) REFERENCES accounts (id) ON DELETE SET NULL
);
CREATE TABLE entry_pins (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	account_id INTEGER NOT NULL, 
	entry_id INTEGER NOT NULL, 
	pinned_at DATETIME NOT NULL, 
	UNIQUE (account_id, entry_id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(entry_id) REFERENCES entries (id) ON DELETE CASCADE
);
CREATE TABLE entry_reads (
	account_id INTEGER NOT NULL, 
	entry_id INTEGER NOT NULL, 
	read_at DATETIME NOT NULL, 
	PRIMARY KEY (account_id, entry_id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(entry_id) REFERENCES entries (id) ON DELETE CASCADE
);
CREATE TABLE entry_tags (
	entry_id INTEGER NOT NULL, 
	tag_id INTEGER NOT NULL, 
	position INTEGER NOT NULL, 
	PRIMARY KEY (entry_id, tag_id), 
	FOREIGN KEY(entry_id) REFERENCES entries (id) ON DELETE CASCADE, 
	FOREIGN KEY(tag_id) REFERENCES tags (id) ON DELETE CASCADE
);
CREATE TABLE entry_votes (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	entry_id INTEGER NOT NULL, 
	account_id INTEGER, 
	value INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	UNIQUE (entry_id, account_id), 
	FOREIGN KEY(entry_id) REFERENCES entries (id) ON DELETE CASCADE, 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE SET NULL
);
CREATE TABLE entry_watchers (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	entry_id INTEGER NOT NULL, 
	position INTEGER NOT NULL, 
	spec JSON NOT NULL, 
	state VARCHAR(16) DEFAULT 'watching' NOT NULL, 
	base_set BOOLEAN DEFAULT 0 NOT NULL, 
	base_text TEXT DEFAULT '' NOT NULL, 
	base_price FLOAT, 
	base_words JSON, 
	base_digest VARCHAR(64) DEFAULT '' NOT NULL, 
	found_price JSON, 
	last_check_at DATETIME, 
	last_result JSON, 
	last_ok BOOLEAN DEFAULT 1 NOT NULL, 
	next_check_at DATETIME, 
	asked BOOLEAN DEFAULT 0 NOT NULL, 
	blocks INTEGER DEFAULT '0' NOT NULL, 
	blocked_status INTEGER, 
	paused_by INTEGER, 
	paused_at DATETIME, 
	last_event_at DATETIME, 
	last_notified_at DATETIME, 
	last_sentence JSON, 
	created_at DATETIME, 
	FOREIGN KEY(entry_id) REFERENCES entries (id) ON DELETE CASCADE, 
	FOREIGN KEY(paused_by) REFERENCES accounts (id) ON DELETE SET NULL
);
CREATE TABLE exports (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	account_id INTEGER NOT NULL, 
	format VARCHAR(8) NOT NULL, 
	lists VARCHAR(24) DEFAULT 'own' NOT NULL, 
	shared BOOLEAN DEFAULT 0 NOT NULL, 
	shots BOOLEAN DEFAULT 0 NOT NULL, 
	copies BOOLEAN DEFAULT 0 NOT NULL, 
	state VARCHAR(16) DEFAULT 'waiting' NOT NULL, 
	error VARCHAR(32) DEFAULT '' NOT NULL, 
	file_name VARCHAR(128) DEFAULT '' NOT NULL, 
	size INTEGER DEFAULT '0' NOT NULL, 
	entries INTEGER DEFAULT '0' NOT NULL, 
	left_out INTEGER DEFAULT '0' NOT NULL, 
	mailed BOOLEAN DEFAULT 0 NOT NULL, 
	created_at DATETIME NOT NULL, 
	started_at DATETIME, 
	finished_at DATETIME, 
	expires_at DATETIME, 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE extension_codes (
	code_hash VARCHAR(64) NOT NULL, 
	account_id INTEGER NOT NULL, 
	challenge VARCHAR(128) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	created_at DATETIME NOT NULL, 
	expires_at DATETIME NOT NULL, 
	tries INTEGER NOT NULL, 
	PRIMARY KEY (code_hash), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE extension_prefs (
	account_id INTEGER NOT NULL, 
	target VARCHAR(16) DEFAULT 'last' NOT NULL, 
	bell BOOLEAN DEFAULT 1 NOT NULL, 
	recent JSON NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (account_id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE failed_unknown (
	id INTEGER NOT NULL, 
	count INTEGER NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE feed_items (
	feed_id INTEGER NOT NULL, 
	url_key VARCHAR(2048) NOT NULL, 
	PRIMARY KEY (feed_id, url_key), 
	FOREIGN KEY(feed_id) REFERENCES feeds (id) ON DELETE CASCADE
);
CREATE TABLE feeds (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	account_id INTEGER NOT NULL, 
	list_id INTEGER, 
	url VARCHAR(2048) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	every INTEGER NOT NULL, 
	paused BOOLEAN NOT NULL, 
	state VARCHAR(12) NOT NULL, 
	error VARCHAR(40) NOT NULL, 
	failures INTEGER NOT NULL, 
	checked_at DATETIME, 
	next_at DATETIME, 
	new_last INTEGER NOT NULL, 
	new_at DATETIME, 
	created_at DATETIME NOT NULL, 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(list_id) REFERENCES lists (id) ON DELETE SET NULL
);
CREATE TABLE former_names (
	id INTEGER NOT NULL, 
	account_id INTEGER, 
	name VARCHAR(64) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE SET NULL
);
CREATE TABLE highlights (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	entry_id INTEGER NOT NULL, 
	version_id INTEGER NOT NULL, 
	start INTEGER NOT NULL, 
	"end" INTEGER NOT NULL, 
	quote TEXT NOT NULL, 
	color VARCHAR(16) NOT NULL, 
	note TEXT DEFAULT '' NOT NULL, 
	search_text TEXT DEFAULT '' NOT NULL, 
	by_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	FOREIGN KEY(entry_id) REFERENCES entries (id) ON DELETE CASCADE, 
	FOREIGN KEY(version_id) REFERENCES versions (id) ON DELETE CASCADE, 
	FOREIGN KEY(by_id) REFERENCES accounts (id) ON DELETE SET NULL
);
CREATE TABLE home_layouts (
	account_id INTEGER NOT NULL, 
	sections JSON NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (account_id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE imports (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	account_id INTEGER NOT NULL, 
	source VARCHAR(24) NOT NULL, 
	file_name VARCHAR(255) DEFAULT '' NOT NULL, 
	state VARCHAR(16) DEFAULT 'reading' NOT NULL, 
	error VARCHAR(32) DEFAULT '' NOT NULL, 
	summary JSON, 
	"plan" JSON, 
	targets JSON, 
	total INTEGER DEFAULT '0' NOT NULL, 
	done INTEGER DEFAULT '0' NOT NULL, 
	result JSON, 
	server_url TEXT DEFAULT '' NOT NULL, 
	server_key TEXT DEFAULT '' NOT NULL, 
	created_at DATETIME NOT NULL, 
	started_at DATETIME, 
	finished_at DATETIME, 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE invites (
	id INTEGER NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	role VARCHAR(16) NOT NULL, 
	email VARCHAR(255) NOT NULL, 
	display_name VARCHAR(80) DEFAULT '' NOT NULL, 
	mailed BOOLEAN DEFAULT 0 NOT NULL, 
	created_by INTEGER, 
	created_at DATETIME NOT NULL, 
	expires_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (token_hash), 
	FOREIGN KEY(created_by) REFERENCES accounts (id) ON DELETE SET NULL
);
CREATE TABLE list_guest_links (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	list_id INTEGER NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	sealed VARCHAR(400) NOT NULL, 
	since DATETIME NOT NULL, 
	expires_at DATETIME, 
	expires_on VARCHAR(10) DEFAULT '' NOT NULL, 
	by_id INTEGER, 
	password_hash VARCHAR(400) DEFAULT '' NOT NULL, 
	options JSON NOT NULL, 
	UNIQUE (list_id), 
	FOREIGN KEY(list_id) REFERENCES lists (id) ON DELETE CASCADE, 
	UNIQUE (token_hash), 
	FOREIGN KEY(by_id) REFERENCES accounts (id) ON DELETE SET NULL
);
CREATE TABLE list_places (
	account_id INTEGER NOT NULL, 
	list_id INTEGER NOT NULL, 
	position INTEGER, 
	"view" VARCHAR(8) DEFAULT '' NOT NULL, 
	PRIMARY KEY (account_id, list_id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(list_id) REFERENCES lists (id) ON DELETE CASCADE
);
CREATE TABLE list_shares (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	list_id INTEGER NOT NULL, 
	account_id INTEGER NOT NULL, 
	level VARCHAR(8) NOT NULL, 
	created_at DATETIME NOT NULL, 
	UNIQUE (list_id, account_id), 
	FOREIGN KEY(list_id) REFERENCES lists (id) ON DELETE CASCADE, 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE lists (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	owner_id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	color VARCHAR(16) NOT NULL, 
	symbol VARCHAR(32) NOT NULL, 
	inbox BOOLEAN DEFAULT 0 NOT NULL, 
	default_view VARCHAR(8) DEFAULT 'rows' NOT NULL, 
	watch_defaults JSON NOT NULL, 
	keep_default VARCHAR(8) DEFAULT 'all' NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	deleted_at DATETIME, 
	deleted_by INTEGER, 
	with_account BOOLEAN DEFAULT 0 NOT NULL, 
	parent_id INTEGER, 
	trashed_with INTEGER, 
	FOREIGN KEY(owner_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(deleted_by) REFERENCES accounts (id) ON DELETE SET NULL, 
	FOREIGN KEY(parent_id) REFERENCES lists (id) ON DELETE SET NULL
);
CREATE TABLE mail_outbox (
	id INTEGER NOT NULL, 
	letter TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	next_at DATETIME, 
	attempts INTEGER NOT NULL, 
	sent_at DATETIME, 
	error VARCHAR(500) NOT NULL, 
	"key" VARCHAR(120), 
	PRIMARY KEY (id)
);
CREATE TABLE mcp_clients (
	id VARCHAR(64) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	redirect_uris JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	last_used_at DATETIME, 
	PRIMARY KEY (id)
);
CREATE TABLE mcp_codes (
	code_hash VARCHAR(64) NOT NULL, 
	client_id VARCHAR(64) NOT NULL, 
	account_id INTEGER NOT NULL, 
	redirect_uri TEXT NOT NULL, 
	challenge VARCHAR(128) NOT NULL, 
	level VARCHAR(16) NOT NULL, 
	extras JSON, 
	expires_at DATETIME NOT NULL, 
	resource TEXT DEFAULT '' NOT NULL, 
	PRIMARY KEY (code_hash), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE mcp_requests (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	account_id INTEGER NOT NULL, 
	key_id INTEGER NOT NULL, 
	key_name VARCHAR(200) NOT NULL, 
	tool VARCHAR(64) NOT NULL, 
	arguments TEXT NOT NULL, 
	digest VARCHAR(64) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	created_at DATETIME NOT NULL, 
	expires_at DATETIME NOT NULL, 
	decided_at DATETIME, 
	decided_by VARCHAR(200) DEFAULT '' NOT NULL, 
	result TEXT, 
	summary TEXT DEFAULT '' NOT NULL, 
	dangerous BOOLEAN DEFAULT '0' NOT NULL, 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE mcp_spent (
	token_hash VARCHAR(64) NOT NULL, 
	key_id INTEGER NOT NULL, 
	spent_at DATETIME NOT NULL, 
	PRIMARY KEY (token_hash)
);
CREATE TABLE mcp_tool_rights (
	key_id INTEGER NOT NULL, 
	tool VARCHAR(64) NOT NULL, 
	value VARCHAR(8) NOT NULL, 
	PRIMARY KEY (key_id, tool)
);
CREATE TABLE notify_entries (
	account_id INTEGER NOT NULL, 
	entry_id INTEGER NOT NULL, 
	beat VARCHAR(8), 
	quiet_through BOOLEAN DEFAULT 0 NOT NULL, 
	mail_off BOOLEAN DEFAULT 0 NOT NULL, 
	PRIMARY KEY (account_id, entry_id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(entry_id) REFERENCES entries (id) ON DELETE CASCADE
);
CREATE TABLE notify_items (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	account_id INTEGER NOT NULL, 
	event_id INTEGER, 
	comment_id INTEGER, 
	entry_id INTEGER NOT NULL, 
	list_id INTEGER NOT NULL, 
	beat VARCHAR(8) NOT NULL, 
	due_at DATETIME NOT NULL, 
	"deferred" BOOLEAN DEFAULT 0 NOT NULL, 
	state VARCHAR(8) NOT NULL, 
	created_at DATETIME NOT NULL, 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(event_id) REFERENCES watch_events (id) ON DELETE CASCADE, 
	FOREIGN KEY(comment_id) REFERENCES entry_comments (id) ON DELETE CASCADE, 
	FOREIGN KEY(entry_id) REFERENCES entries (id) ON DELETE CASCADE
);
CREATE TABLE notify_lists (
	account_id INTEGER NOT NULL, 
	list_id INTEGER NOT NULL, 
	beats JSON NOT NULL, 
	ways JSON, 
	bundle BOOLEAN DEFAULT 1 NOT NULL, 
	PRIMARY KEY (account_id, list_id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(list_id) REFERENCES lists (id) ON DELETE CASCADE
);
CREATE TABLE notify_sends (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	account_id INTEGER NOT NULL, 
	way VARCHAR(8) NOT NULL, 
	form VARCHAR(8) NOT NULL, 
	items JSON NOT NULL, 
	since DATETIME, 
	"deferred" BOOLEAN DEFAULT 0 NOT NULL, 
	state VARCHAR(8) NOT NULL, 
	tries INTEGER NOT NULL, 
	next_at DATETIME NOT NULL, 
	failing_since DATETIME, 
	error TEXT DEFAULT '' NOT NULL, 
	"key" VARCHAR(80) NOT NULL, 
	created_at DATETIME NOT NULL, 
	sent_at DATETIME, 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	UNIQUE ("key")
);
CREATE TABLE oidc_links (
	id INTEGER NOT NULL, 
	provider_id INTEGER NOT NULL, 
	subject VARCHAR(255) NOT NULL, 
	account_id INTEGER NOT NULL, 
	issuer VARCHAR(500) NOT NULL, 
	email VARCHAR(320), 
	created_at DATETIME NOT NULL, 
	last_used_at DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (provider_id, subject), 
	UNIQUE (provider_id, account_id), 
	FOREIGN KEY(provider_id) REFERENCES oidc_providers (id) ON DELETE CASCADE, 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);
CREATE TABLE oidc_providers (
	id INTEGER NOT NULL, 
	slug VARCHAR(40) NOT NULL, 
	label VARCHAR(64) NOT NULL, 
	issuer VARCHAR(500) NOT NULL, 
	client_id VARCHAR(255) NOT NULL, 
	client_secret_enc TEXT NOT NULL, 
	scopes VARCHAR(500) NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	auto_create BOOLEAN NOT NULL, 
	trusts_second_factor BOOLEAN NOT NULL, 
	managed VARCHAR(20) NOT NULL, 
	position INTEGER NOT NULL, 
	redirect_path VARCHAR(300) NOT NULL, 
	registered_redirect VARCHAR(500) DEFAULT '' NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (slug)
);
CREATE TABLE passkeys (
	id VARCHAR(32) NOT NULL, 
	account_id INTEGER NOT NULL, 
	credential_id BLOB NOT NULL, 
	public_key BLOB NOT NULL, 
	sign_count INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	created_at DATETIME NOT NULL, 
	last_used_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	UNIQUE (credential_id)
);
CREATE TABLE password_resets (
	id INTEGER NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	account_id INTEGER NOT NULL, 
	created_by INTEGER, 
	created_at DATETIME NOT NULL, 
	expires_at DATETIME NOT NULL, 
	origin VARCHAR(16) DEFAULT 'operator' NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (token_hash), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(created_by) REFERENCES accounts (id) ON DELETE SET NULL
);
CREATE TABLE rearchive_items (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	job_id INTEGER NOT NULL, 
	entry_id INTEGER NOT NULL, 
	state VARCHAR(12) NOT NULL, 
	reason VARCHAR(40) DEFAULT '' NOT NULL, 
	done_at DATETIME, 
	FOREIGN KEY(job_id) REFERENCES rearchive_jobs (id) ON DELETE CASCADE, 
	FOREIGN KEY(entry_id) REFERENCES entries (id) ON DELETE CASCADE
);
CREATE TABLE rearchive_jobs (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	account_id INTEGER NOT NULL, 
	wide BOOLEAN DEFAULT 0 NOT NULL, 
	scope VARCHAR(12) NOT NULL, 
	list_id INTEGER, 
	sublists BOOLEAN DEFAULT 0 NOT NULL, 
	source_id INTEGER, 
	total INTEGER NOT NULL, 
	state VARCHAR(12) NOT NULL, 
	end_reason VARCHAR(12) DEFAULT '' NOT NULL, 
	closed BOOLEAN DEFAULT 0 NOT NULL, 
	created_at DATETIME NOT NULL, 
	ended_at DATETIME, 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(list_id) REFERENCES lists (id) ON DELETE SET NULL
);
CREATE TABLE search_rows (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	version_id INTEGER NOT NULL, 
	entry_id INTEGER NOT NULL
);
CREATE TABLE search_state (
	id INTEGER NOT NULL, 
	upto INTEGER NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE settings (
	"key" VARCHAR(64) NOT NULL, 
	value JSON, 
	PRIMARY KEY ("key")
);
CREATE TABLE setup_claims (
	id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE tags (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	fold VARCHAR(200) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	UNIQUE (fold)
);
CREATE TABLE unseen_events (
	account_id INTEGER NOT NULL, 
	event_id INTEGER NOT NULL, 
	entry_id INTEGER NOT NULL, 
	PRIMARY KEY (account_id, event_id), 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(event_id) REFERENCES watch_events (id) ON DELETE CASCADE, 
	FOREIGN KEY(entry_id) REFERENCES entries (id) ON DELETE CASCADE
);
CREATE TABLE versions (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	entry_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	reason VARCHAR(16) NOT NULL, 
	kind VARCHAR(8) NOT NULL, 
	folder VARCHAR(64) NOT NULL, 
	text TEXT DEFAULT '' NOT NULL, 
	digest VARCHAR(64) DEFAULT '' NOT NULL, 
	title TEXT DEFAULT '' NOT NULL, 
	final_url TEXT DEFAULT '' NOT NULL, 
	via_browser BOOLEAN DEFAULT 0 NOT NULL, 
	shot_bytes INTEGER DEFAULT '0' NOT NULL, 
	shot_cut BOOLEAN DEFAULT 0 NOT NULL, 
	shot_width INTEGER DEFAULT '0' NOT NULL, 
	shot_height INTEGER DEFAULT '0' NOT NULL, 
	shot_missing VARCHAR(32) DEFAULT '' NOT NULL, 
	file_name VARCHAR(32) DEFAULT '' NOT NULL, 
	upload_name VARCHAR(255) DEFAULT '' NOT NULL, 
	file_type VARCHAR(64) DEFAULT '' NOT NULL, 
	file_bytes INTEGER DEFAULT '0' NOT NULL, 
	pdf_bytes INTEGER DEFAULT '0' NOT NULL, 
	html_bytes INTEGER DEFAULT '0' NOT NULL, 
	pdf_missing VARCHAR(32) DEFAULT '' NOT NULL, 
	html_missing VARCHAR(32) DEFAULT '' NOT NULL, 
	shot_dropped BOOLEAN DEFAULT 0 NOT NULL, 
	text_dropped BOOLEAN DEFAULT 0 NOT NULL, 
	watcher_id INTEGER, 
	sentence JSON, 
	areas JSON, 
	offers JSON, 
	FOREIGN KEY(entry_id) REFERENCES entries (id) ON DELETE CASCADE
);
CREATE TABLE watch_events (
	id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, 
	entry_id INTEGER NOT NULL, 
	watcher_id INTEGER, 
	kind VARCHAR(16) NOT NULL, 
	sentence JSON NOT NULL, 
	version_before INTEGER, 
	version_after INTEGER, 
	notify BOOLEAN DEFAULT 0 NOT NULL, 
	topic VARCHAR(8) DEFAULT '' NOT NULL, 
	created_at DATETIME NOT NULL, 
	FOREIGN KEY(entry_id) REFERENCES entries (id) ON DELETE CASCADE, 
	FOREIGN KEY(watcher_id) REFERENCES entry_watchers (id) ON DELETE SET NULL
);
CREATE INDEX entries_list_created ON entries (list_id, created_at);
CREATE INDEX entries_list_key ON entries (list_id, url_key);
CREATE INDEX entries_list_position ON entries (list_id, position);
CREATE INDEX highlights_version_start ON highlights (version_id, start);
CREATE INDEX ix_accounts_email_lower ON accounts (lower(email));
CREATE INDEX ix_api_keys_account_id ON api_keys (account_id);
CREATE INDEX ix_api_keys_client_id ON api_keys (client_id);
CREATE INDEX ix_api_keys_refresh_hash ON api_keys (refresh_hash);
CREATE INDEX ix_api_tokens_account_id ON api_tokens (account_id);
CREATE INDEX ix_auth_sessions_account_id ON auth_sessions (account_id);
CREATE UNIQUE INDEX ix_auth_sessions_uid ON auth_sessions (uid);
CREATE INDEX ix_entries_alive_due_at ON entries (alive_due_at);
CREATE INDEX ix_entries_archive_due_at ON entries (archive_due_at);
CREATE INDEX ix_entries_deleted_at ON entries (deleted_at);
CREATE INDEX ix_entries_list_id ON entries (list_id);
CREATE INDEX ix_entries_next_fetch_at ON entries (next_fetch_at);
CREATE INDEX ix_entry_comments_author_id ON entry_comments (author_id);
CREATE INDEX ix_entry_comments_entry ON entry_comments (entry_id, created_at);
CREATE INDEX ix_entry_guest_links_owner_id ON entry_guest_links (owner_id);
CREATE INDEX ix_entry_pins_account_id ON entry_pins (account_id);
CREATE INDEX ix_entry_pins_entry_id ON entry_pins (entry_id);
CREATE INDEX ix_entry_reads_entry_id ON entry_reads (entry_id);
CREATE INDEX ix_entry_tags_tag_id ON entry_tags (tag_id);
CREATE INDEX ix_entry_votes_account_id ON entry_votes (account_id);
CREATE INDEX ix_entry_votes_entry_id ON entry_votes (entry_id);
CREATE INDEX ix_entry_watchers_entry_id ON entry_watchers (entry_id);
CREATE INDEX ix_entry_watchers_next_check_at ON entry_watchers (next_check_at);
CREATE INDEX ix_exports_account_id ON exports (account_id);
CREATE INDEX ix_exports_expires_at ON exports (expires_at);
CREATE INDEX ix_exports_state ON exports (state);
CREATE INDEX ix_extension_codes_account_id ON extension_codes (account_id);
CREATE INDEX ix_feeds_account_id ON feeds (account_id);
CREATE INDEX ix_feeds_list_id ON feeds (list_id);
CREATE INDEX ix_feeds_next_at ON feeds (next_at);
CREATE INDEX ix_former_names_account_id ON former_names (account_id);
CREATE INDEX ix_former_names_lower ON former_names (lower(name));
CREATE INDEX ix_highlights_entry_id ON highlights (entry_id);
CREATE INDEX ix_imports_account_id ON imports (account_id);
CREATE INDEX ix_imports_state ON imports (state);
CREATE INDEX ix_list_shares_account_id ON list_shares (account_id);
CREATE INDEX ix_list_shares_list_id ON list_shares (list_id);
CREATE INDEX ix_lists_deleted_at ON lists (deleted_at);
CREATE INDEX ix_lists_owner_id ON lists (owner_id);
CREATE INDEX ix_lists_parent_id ON lists (parent_id);
CREATE UNIQUE INDEX ix_mail_outbox_key ON mail_outbox ("key");
CREATE INDEX ix_mail_outbox_next_at ON mail_outbox (next_at);
CREATE INDEX ix_mcp_codes_account_id ON mcp_codes (account_id);
CREATE INDEX ix_mcp_requests_account_id ON mcp_requests (account_id);
CREATE INDEX ix_mcp_requests_key_id ON mcp_requests (key_id);
CREATE INDEX ix_mcp_requests_status ON mcp_requests (status);
CREATE INDEX ix_mcp_spent_key_id ON mcp_spent (key_id);
CREATE INDEX ix_notify_entries_entry_id ON notify_entries (entry_id);
CREATE INDEX ix_notify_items_account ON notify_items (account_id, state);
CREATE INDEX ix_notify_items_comment_id ON notify_items (comment_id);
CREATE INDEX ix_notify_items_due ON notify_items (state, due_at);
CREATE INDEX ix_notify_items_entry_id ON notify_items (entry_id);
CREATE INDEX ix_notify_items_event_id ON notify_items (event_id);
CREATE INDEX ix_notify_lists_list_id ON notify_lists (list_id);
CREATE INDEX ix_notify_sends_account_way ON notify_sends (account_id, way, state);
CREATE INDEX ix_notify_sends_due ON notify_sends (state, next_at);
CREATE INDEX ix_oidc_links_account_id ON oidc_links (account_id);
CREATE INDEX ix_oidc_links_provider_id ON oidc_links (provider_id);
CREATE INDEX ix_passkeys_account_id ON passkeys (account_id);
CREATE INDEX ix_password_resets_account_id ON password_resets (account_id);
CREATE INDEX ix_rearchive_jobs_account_id ON rearchive_jobs (account_id);
CREATE INDEX ix_rearchive_jobs_state ON rearchive_jobs (state);
CREATE INDEX ix_search_rows_entry_id ON search_rows (entry_id);
CREATE INDEX ix_unseen_events_account_entry ON unseen_events (account_id, entry_id);
CREATE INDEX ix_unseen_events_entry_id ON unseen_events (entry_id);
CREATE INDEX ix_versions_entry_id ON versions (entry_id);
CREATE INDEX ix_watch_events_created_at ON watch_events (created_at);
CREATE INDEX ix_watch_events_entry_at ON watch_events (entry_id, created_at);
CREATE INDEX ix_watch_events_watcher_id ON watch_events (watcher_id);
CREATE UNIQUE INDEX one_inbox_per_account ON lists (owner_id) WHERE inbox = 1;
CREATE INDEX rearchive_items_entry_state ON rearchive_items (entry_id, state);
CREATE INDEX rearchive_items_job_state ON rearchive_items (job_id, state);
CREATE UNIQUE INDEX search_rows_version ON search_rows (version_id);
CREATE UNIQUE INDEX uq_accounts_name_lower ON accounts (lower(name));
CREATE INDEX versions_entry_made ON versions (entry_id, created_at);
