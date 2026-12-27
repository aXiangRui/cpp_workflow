#include <curl/curl.h>
#include <nlohmann/json.hpp>
#include <sqlite3.h>

#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>

namespace
{
    std::size_t Append(char* bytes, std::size_t size, std::size_t count, void* output) noexcept
    {
        try
        {
            static_cast<std::string*>(output)->append(bytes, size * count);
            return size * count;
        }
        catch (...)
        {
            // C 回调不能向 libcurl 抛出异常。
            return 0;
        }
    }

    void Check(bool success, const char* message)
    {
        if (!success)
        {
            throw std::runtime_error(message);
        }
    }

    void TestDependencies(const std::string& port)
    {
        sqlite3* raw_db = nullptr;
        const int result = sqlite3_open(":memory:", &raw_db);
        std::unique_ptr<sqlite3, decltype(&sqlite3_close)> db(raw_db, sqlite3_close);
        Check(result == SQLITE_OK, "SQLite open failed");
        const char* sql = "CREATE VIRTUAL TABLE notes USING fts5(body);"
                          "INSERT INTO notes VALUES('递归');";
        Check(sqlite3_exec(db.get(), sql, nullptr, nullptr, nullptr) == SQLITE_OK, "FTS5 write failed");
        sqlite3_stmt* raw_stmt = nullptr;
        const char* query = "SELECT body FROM notes WHERE notes MATCH '递归'";
        Check(sqlite3_prepare_v2(db.get(), query, -1, &raw_stmt, nullptr) == SQLITE_OK, "Prepare failed");
        std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)> statement(raw_stmt, sqlite3_finalize);
        Check(sqlite3_step(statement.get()) == SQLITE_ROW, "FTS5 lookup failed");
        const std::string topic = reinterpret_cast<const char*>(sqlite3_column_text(statement.get(), 0));

        const auto* info = curl_version_info(CURLVERSION_NOW);
        Check(info && (info->features & CURL_VERSION_SSL), "Missing TLS support");
        std::unique_ptr<CURL, decltype(&curl_easy_cleanup)> client(curl_easy_init(), curl_easy_cleanup);
        Check(client != nullptr, "curl initialization failed");
        const auto url = "http://127.0.0.1:" + port + "/echo";
        const auto body = nlohmann::json{{"topic", topic}}.dump();
        std::string reply;
        curl_easy_setopt(client.get(), CURLOPT_URL, url.c_str());
        curl_easy_setopt(client.get(), CURLOPT_NOPROXY, "*");
        curl_easy_setopt(client.get(), CURLOPT_TIMEOUT, 5L);
        curl_easy_setopt(client.get(), CURLOPT_POSTFIELDS, body.c_str());
        curl_easy_setopt(client.get(), CURLOPT_WRITEFUNCTION, Append);
        curl_easy_setopt(client.get(), CURLOPT_WRITEDATA, &reply);
        Check(curl_easy_perform(client.get()) == CURLE_OK, "Local POST failed");
        Check(nlohmann::json::parse(reply).at("received") == "递归", "Invalid JSON reply");
        std::cout << "SQLite " << sqlite3_libversion() << " FTS5, " << curl_version()
                  << ", JSON " << nlohmann::json::meta().at("version").at("string") << '\n';
    }
}

int main(int argc, char** argv)
{
    if (argc != 2 || curl_global_init(CURL_GLOBAL_DEFAULT) != CURLE_OK)
    {
        return 1;
    }
    int status = 0;
    try
    {
        TestDependencies(argv[1]);
    }
    catch (const std::exception& error)
    {
        std::cerr << error.what() << '\n';
        status = 1;
    }
    curl_global_cleanup();
    return status;
}
