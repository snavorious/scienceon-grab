local urlparse = require("socket.url")
local https = require("ssl.https")
local cjson = require("cjson")
local html_entities = require("htmlEntities")

local item_dir = os.getenv("item_dir")
local warc_file_base = os.getenv("warc_file_base")
local item_map = cjson.decode(os.getenv("item_map") or "{}")

local item_type = nil
local item_value = nil
local item_name = nil
local item_key = nil

local url_count = 0
local tries = 0
local downloaded = {}
local addedtolist = {}
local abortgrab = false
local killgrab = false
local logged_response = false
local status_code = 0
local retry_url = false

local discovered_outlinks = {}
local discovered_items = {}
local bad_items = {}
local ids = {}
local context = {}

abort_item = function(item)
  abortgrab = true
  if not item then
    item = item_name
  end
  if item and not bad_items[item] then
    io.stdout:write("Aborting item " .. item .. ".\n")
    io.stdout:flush()
    bad_items[item] = true
  end
end

kill_grab = function()
  io.stdout:write("Aborting crawling.\n")
  io.stdout:flush()
  killgrab = true
end

read_file = function(file)
  if file then
    local f = assert(io.open(file, "rb"))
    local body = f:read("*all")
    f:close()
    return body
  end
  return ""
end

processed = function(url)
  return downloaded[url] or addedtolist[url]
end

local function percent_encode_url(newurl)
  return (string.gsub(newurl, "(.)", function(c)
    local b = string.byte(c)
    if b < 32 or b > 126 or c == " " then
      return string.format("%%%02X", b)
    end
    return c
  end))
end

local function extract_outlinks(text)
  if not text or text == "" then
    return
  end
  for u in string.gmatch(text, "https?://[^%s<>\"')%]]+") do
    u = string.gsub(u, "[%)%.,;:!%?'\"]+$", "")
    local parsed = urlparse.parse(u)
    local host = parsed and parsed.host and string.lower(parsed.host) or ""
    if host ~= "" and host ~= "kisti.re.kr" and not string.match(host, "%.kisti%.re%.kr$") then
      discovered_outlinks[u] = true
    end
  end
end

find_item = function(url)
  local mapped = item_map[url]
  if not mapped and string.sub(url, 1, 12) == "item-name://" then
    mapped = string.sub(url, 13)
  end
  if mapped then
    local t, v = string.match(mapped, "^([^:]+):(.+)$")
    if t and v then
      return { ["type"] = t, ["value"] = v, ["raw"] = mapped }
    end
  end
  local cn = string.match(url, "^https?://scienceon%.kisti%.re%.kr/srch/selectPORSrchArticle%.do%?cn=([A-Za-z0-9]+)")
  if cn then
    return { ["type"] = "article", ["value"] = cn, ["raw"] = "article:" .. cn }
  end
  return nil
end

set_item = function(url)
  if ids[url] then
    return nil
  end
  if item_name and not item_map[url] and string.sub(url, 1, 12) ~= "item-name://" then
    return nil
  end
  local found = find_item(url)
  if found then
    local new_key = found["type"] .. ":" .. found["value"]
    if new_key ~= item_key then
      ids = {}
      context = { ["viewers"] = {}, ["pdfs"] = {} }
      item_key = new_key
      item_type = found["type"]
      item_value = found["value"]
      item_name = found["raw"] or new_key
      ids[url] = true
      abortgrab = false
      tries = 0
      retry_url = false
      io.stdout:write("Archiving item " .. item_name .. "\n")
      io.stdout:flush()
    end
  end
end

allowed = function(url, parenturl)
  if ids[url] then
    return true
  end
  if context["viewers"] and context["viewers"][url] then
    return true
  end
  if context["pdfs"] and context["pdfs"][url] then
    return true
  end
  local found = find_item(url)
  if found then
    local k = found["type"] .. ":" .. found["value"]
    if k == item_key then
      return true
    end
    discovered_items[found["raw"] or k] = true
    return false
  end
  local parsed = urlparse.parse(url)
  local host = parsed and parsed.host and string.lower(parsed.host) or ""
  if host ~= "" and host ~= "kisti.re.kr" and not string.match(host, "%.kisti%.re%.kr$") then
    discovered_outlinks[url] = true
  end
  return false
end

wget.callbacks.download_child_p = function(urlpos, parent, depth, start_url_parsed, iri, verdict, reason)
  return false
end

wget.callbacks.get_urls = function(file, url, is_css, iri)
  local urls = {}
  downloaded[url] = true
  if abortgrab then
    return {}
  end

  if status_code ~= 200 then
    return urls
  end

  if string.match(url, "selectPORSrchArticle%.do") then
    local html = read_file(file)
    local has_title = false
    for meta_tag in string.gmatch(html, "<meta%s+([^>]+)>") do
      local name = string.match(meta_tag, 'name="citation_([a-z_]+)"')
      local content = string.match(meta_tag, 'content="([^"]*)"')
      if name and content then
        if name == "title" and content ~= "" then
          has_title = true
        elseif name == "keywords" or name == "abstract" then
          extract_outlinks(html_entities.decode(content))
        elseif name == "pdf_url" and content ~= "" then
          local viewer_url = urlparse.absolute(url, html_entities.decode(content))
          viewer_url = percent_encode_url(viewer_url)
          if not processed(viewer_url) then
            context["viewers"][viewer_url] = true
            ids[viewer_url] = true
            addedtolist[viewer_url] = true
            table.insert(urls, { url = viewer_url })
          end
        end
      end
    end
    for abs_blk in string.gmatch(html, '<p class="abstract[^"]*">(.-)</p>') do
      extract_outlinks(html_entities.decode(abs_blk))
    end
    if not has_title then
      return {}
    end
  elseif (context["viewers"] and context["viewers"][url]) or string.match(url, "/commons/util/originalView%.do") then
    local html = read_file(file)
    local docurl = string.match(html, "var%s+docurl%s*=%s*'([^']+)'")
                or string.match(html, 'var%s+docurl%s*=%s*"([^"]+)"')
    if docurl and docurl ~= "" then
      local pdf_url = urlparse.absolute(url, html_entities.decode(docurl))
      pdf_url = percent_encode_url(pdf_url)
      if not processed(pdf_url) then
        context["pdfs"][pdf_url] = true
        ids[pdf_url] = true
        addedtolist[pdf_url] = true
        table.insert(urls, {
          url = pdf_url,
          headers = { ["Referer"] = url }
        })
      end
    end
  end

  return urls
end

wget.callbacks.write_to_warc = function(url, http_stat)
  status_code = http_stat["statcode"]
  set_item(url["url"])

  url_count = url_count + 1
  io.stdout:write(url_count .. "=" .. status_code .. " " .. url["url"] .. " \n")
  io.stdout:flush()
  logged_response = true

  if not item_name then
    abort_item()
    return false
  end
  if abortgrab then
    return false
  end
  if http_stat["res"] < 0 then
    retry_url = true
    return false
  end
  if status_code == 404 then
    retry_url = false
    return false
  end
  if status_code ~= 200 then
    retry_url = true
    return false
  end
  if http_stat["contlen"] >= 0 and http_stat["len"] ~= http_stat["contlen"] then
    retry_url = true
    return false
  end

  retry_url = false
  tries = 0
  return true
end

wget.callbacks.httploop_result = function(url, err, http_stat)
  status_code = http_stat["statcode"]
  if killgrab then
    return wget.actions.ABORT
  end
  if string.sub(url["url"], 1, 12) == "item-name://" then
    set_item(url["url"])
    return wget.actions.EXIT
  end
  set_item(url["url"])

  if not logged_response then
    url_count = url_count + 1
    io.stdout:write(url_count .. "=" .. status_code .. " " .. url["url"] .. " \n")
    io.stdout:flush()
    retry_url = true
  end
  logged_response = false

  if abortgrab then
    abort_item()
    return wget.actions.EXIT
  end

  if status_code == 0 or http_stat["res"] < 0 or retry_url then
    tries = tries + 1
    if tries > 5 then
      tries = 0
      abort_item()
      return wget.actions.EXIT
    end
    local sleep_time = math.max(2, math.random(
      math.floor(math.pow(2, tries - 0.5)),
      math.floor(math.pow(2, tries))
    ))
    os.execute("sleep " .. sleep_time)
    return wget.actions.CONTINUE
  end

  downloaded[url["url"]] = true
  tries = 0
  return wget.actions.NOTHING
end

wget.callbacks.finish = function(start_time, end_time, wall_time, numurls, total_downloaded_bytes, total_download_time)
  local file = io.open(item_dir .. "/" .. warc_file_base .. "_bad-items.txt", "w")
  if file then
    for item, _ in pairs(bad_items) do
      file:write(item .. "\n")
    end
    file:close()
  end

  local urls_key = os.getenv("SCIENCEON_URLS_BACKFEED_KEY")
  if urls_key and urls_key ~= "" then
    local payload = nil
    local count = 0
    for item, _ in pairs(discovered_outlinks) do
      payload = payload and (payload .. "\0" .. item) or item
      count = count + 1
      if count == 1000 then
        https.request("https://legacy-api.arpa.li/backfeed/legacy/" .. urls_key, payload .. "\0")
        payload = nil
        count = 0
      end
    end
    if payload then
      https.request("https://legacy-api.arpa.li/backfeed/legacy/" .. urls_key, payload .. "\0")
    end
  end
end

wget.callbacks.before_exit = function(exit_status, exit_status_string)
  if killgrab then
    return wget.exits.IO_FAIL
  end
  if abortgrab then
    abort_item()
  end
  return exit_status
end
